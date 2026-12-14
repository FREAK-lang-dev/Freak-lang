#!/usr/bin/env python3
"""Independent raw-socket HTTP corpus against production C and scalar LLVM APIs.

Builds only small runtime harnesses. No compiler bootstrap, network dependency,
Node generator, third-party Python module, or server outside numeric loopback.
The fixture application owns its routing; the runtime only parses and sends.
"""
from __future__ import annotations
import argparse
import datetime
import email.utils
import hashlib
import http.client
import json
import os
from pathlib import Path
import select
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import threading


class HttpProgress:
    """Atomically retain completed matrices and bounded active gate context."""

    MAX_REPORT_BYTES = 1024 * 1024

    def __init__(self, path: Path | None, report: dict, expected_matrices: int):
        if type(expected_matrices) is not int or expected_matrices < 1:
            raise ValueError('invalid HTTP checkpoint matrix count')
        self.path = path
        self.report = report
        self.report['progress'] = {
            'schema': 1, 'outcome': 'running', 'sequence': 0,
            'completed_matrices': len(report['matrices']),
            'expected_matrices': expected_matrices,
            'active': {'phase': 'report-start'},
        }

    def __enter__(self):
        self._write()
        return self

    def __exit__(self, kind, error, traceback):
        if error is not None:
            self.report['progress']['outcome'] = 'failed'
            self.report['progress']['exception_type'] = kind.__name__
            try:
                self._write()
            except BaseException as recording_error:
                # A checkpoint failure must not replace the verification cause.
                try:
                    if hasattr(error, 'add_note'):
                        error.add_note('HTTP checkpoint recording failed: ' +
                                       type(recording_error).__name__)
                except BaseException:
                    pass
            return False
        if self.report['progress']['outcome'] != 'passed':
            raise RuntimeError('HTTP verification ended without a passing checkpoint')
        return False

    def stage(self, phase: str, fixture: str | None = None, *, case: int | None = None):
        active = self.report['progress']['active']
        active['phase'] = self._label(phase)
        for key, value in (('fixture', fixture), ('case', case)):
            if value is None:
                active.pop(key, None)
            else:
                if key == 'case':
                    if type(value) is not int or value < 0:
                        raise ValueError('invalid HTTP checkpoint case')
                    active[key] = value
                else:
                    active[key] = self._label(value)
        self._write()

    def matrix_started(self, field: str, adapter: str, optimization: int):
        if field not in ('adapter', 'backend') or adapter not in ('c', 'llvm'):
            raise ValueError('invalid HTTP checkpoint matrix')
        if optimization not in (0, 2, 3):
            raise ValueError('invalid HTTP checkpoint optimization')
        self.report['progress']['active'] = {
            'phase': 'matrix-start', field: adapter, 'optimization': optimization,
        }
        self._write()

    def matrix_finished(self):
        self.report['progress']['completed_matrices'] = len(self.report['matrices'])
        self.report['progress']['active'] = {'phase': 'matrix-finish'}
        self._write()

    def passed(self):
        if (self.report.get('pinned_inputs_unchanged') is not True or
                self.report['progress']['completed_matrices'] !=
                self.report['progress']['expected_matrices']):
            raise RuntimeError('HTTP checkpoint cannot pass before final input verification')
        self.report['progress']['outcome'] = 'passed'
        self.report['progress']['active'] = {'phase': 'complete'}
        self._write()

    @staticmethod
    def _label(value):
        if not isinstance(value, str) or not value or len(value) > 160:
            raise ValueError('invalid HTTP checkpoint label')
        return value

    def _write(self):
        if self.path is None:
            return
        self.report['progress']['sequence'] += 1
        payload = (json.dumps(self.report, indent=2) + '\n').encode('utf-8')
        if len(payload) > self.MAX_REPORT_BYTES:
            raise ValueError('HTTP checkpoint exceeds bounded report size')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        primary = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=self.path.parent, prefix='.' + self.path.name + '-', delete=False
            ) as stream:
                temporary = Path(stream.name)
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        except BaseException as error:
            primary = error
            raise
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except BaseException as cleanup_error:
                    if primary is None:
                        raise
                    try:
                        primary.add_note('HTTP staged-file cleanup failed: ' +
                                         type(cleanup_error).__name__[:160])
                    except BaseException:
                        pass

    @classmethod
    def read(cls, path: Path):
        """Reject torn, oversized, or inconsistent checkpoints before admission."""
        with path.open('rb') as stream:
            payload = stream.read(cls.MAX_REPORT_BYTES + 1)
        if len(payload) > cls.MAX_REPORT_BYTES:
            raise ValueError('HTTP checkpoint exceeds bounded report size')
        report = json.loads(payload)
        progress = report['progress']
        if (type(progress['schema']) is not int or progress['schema'] != 1
                or progress['outcome'] not in ('running', 'failed', 'passed')
                or type(progress['sequence']) is not int or progress['sequence'] < 1
                or not isinstance(report['matrices'], list)
                or type(progress['completed_matrices']) is not int
                or type(progress['expected_matrices']) is not int
                or progress['expected_matrices'] < 1
                or progress['completed_matrices'] != len(report['matrices'])
                or not 0 <= progress['completed_matrices'] <= progress['expected_matrices']
                or not isinstance(progress['active'], dict)):
            raise ValueError('inconsistent HTTP checkpoint')
        cls._label(progress['active']['phase'])
        if progress['outcome'] == 'passed' and (
            report.get('pinned_inputs_unchanged') is not True or
            progress['completed_matrices'] != progress['expected_matrices'] or
            progress['active'] != {'phase': 'complete'}
        ):
            raise ValueError('incomplete HTTP checkpoint cannot pass')
        return report

HARNESS = r'''
/* Defer only the HTTP include so its sends can be observed without changing
   the shared socket substrate or the Linux corpus send instrumentation. */
#define FREAK_V35_HTTP_INCLUDED 1
#include "freak_runtime.c"
#undef FREAK_V35_HTTP_INCLUDED
#ifndef FREAK_V35_JSON_INCLUDED
#include "freak_v35_json.inc"
#endif
#ifdef _WIN32
static int stop_fixture_send(SOCKET,const char *,int,int);
#else
static ssize_t stop_fixture_send(int,const void *,size_t,int);
#endif
#define send stop_fixture_send
#include "freak_v35_http.inc"
#undef send
#include <assert.h>
#ifndef _WIN32
#include <dirent.h>
#include <pthread.h>
#endif
#ifdef USE_LLVM_ADAPTER
#define H(name) freak_llvm_http_server_##name
#define freak_llvm_http_server_live_connections freak_http_server_live_connections
#define J(name) freak_llvm_json_document_##name
#define W(s) ((int64_t)(intptr_t)(s))
static freak_word view(int64_t w) { return freak_llvm_word_view(w); }
static void drop(int64_t w) { freak_llvm_word_release_replaced(w,0); }
#else
#define H(name) freak_http_server_##name
#define J(name) freak_json_document_##name
#define W(s) freak_word_lit(s)
static freak_word view(freak_word w) { return w; }
static void drop(freak_word w) { freak_word_release_owned(&w); }
#endif
#define REQUIRE(c) do { if(!(c)) { fprintf(stderr,"FAIL at %d\n",__LINE__); exit(2); } } while(0)
static int64_t bytes(const void *data,size_t length) { int64_t b=freak_byte_buffer_with_capacity(length); freak_byte_buffer_record *r=freak_byte_buffer_require(b,"fixture"); if(length) memcpy(r->data,data,length);r->length=length;return b; }
static int fds(void) {
#ifdef __linux__
    DIR *d=opendir("/proc/self/fd"); REQUIRE(d);int n=0;struct dirent *e;while((e=readdir(d)))if(strcmp(e->d_name,".")&&strcmp(e->d_name,".."))n++;closedir(d);return n;
#else
    return -1;
#endif
}
static void base(void) {
    REQUIRE(H(live_servers)()==0&&H(live_requests)()==0&&H(live_sockets)()==0);
    REQUIRE(!freak_byte_buffer_live_count&&!freak_c_owned_word_count&&!freak_llvm_owned_count&&!freak_json_live_documents&&!freak_json_live_nodes);
}
static void bind_tests(void) {
    int64_t s=H(open)(0); REQUIRE(H(status)(s)==0&&H(local_port)(s)>0);
    int64_t occupied=H(open)(H(local_port)(s)); REQUIRE(H(status)(occupied)==2);__auto_type error=H(error)(occupied);REQUIRE(view(error).length);drop(error);H(close)(occupied);
    int port=H(local_port)(s);H(close)(s);s=H(open)(port);REQUIRE(H(status)(s)==0);H(close)(s);
    s=H(bind)(W("0.0.0.0"),0,0);REQUIRE(H(status)(s)==2);H(close)(s);
    s=H(bind)(W("0.0.0.0"),0,1);REQUIRE(H(status)(s)==0);H(close)(s);
    s=H(bind)(W("localhost"),0,0);REQUIRE(H(status)(s)==2);H(close)(s);
    s=H(open)(-1);REQUIRE(H(status)(s)==2);H(close)(s);
    s=H(bind)(W("::1"),0,0);if(H(status)(s)==0) REQUIRE(H(local_port)(s)>0);H(close)(s);
    base();
}
typedef struct {
    int64_t server,request;
    bool writing,positive_partial;
    atomic_bool ready,completed,probe_failed;
    atomic_size_t send_calls,sent_bytes;
    atomic_int send_buffer,backpressure;
    int sent,receive_buffer;
    freak_native_socket send_socket;
} stop_context;
static _Thread_local stop_context *stop_write_context;
static int stop_socket_error(void) {
#ifdef _WIN32
    return WSAGetLastError();
#else
    return errno;
#endif
}
static void stop_restore_socket_error(int error) {
#ifdef _WIN32
    WSASetLastError(error);
#else
    errno=error;
#endif
}
static bool stop_would_block(int error) {
#ifdef _WIN32
    return error==WSAEWOULDBLOCK;
#else
    return error==EAGAIN||error==EWOULDBLOCK;
#endif
}
/* Zero means the actual SDK reports no writability, not a fabricated send
   failure. Error/hangup readiness never counts as backpressure. */
static int stop_write_probe(freak_native_socket socket) {
#ifdef _WIN32
    fd_set writes,errors;FD_ZERO(&writes);FD_ZERO(&errors);FD_SET(socket,&writes);FD_SET(socket,&errors);
    struct timeval timeout={0};int result=select(0,NULL,&writes,&errors,&timeout);
    if(result<0||(result>0&&FD_ISSET(socket,&errors)))return -1;
    return result==0?0:FD_ISSET(socket,&writes)?1:-1;
#else
    struct pollfd descriptor={socket,POLLOUT,0};int result=poll(&descriptor,1,0);
    if(result<0||(descriptor.revents&(POLLERR|POLLHUP|POLLNVAL)))return -1;
    return result==0?0:(descriptor.revents&POLLOUT)?1:-1;
#endif
}
#ifdef _WIN32
static int stop_fixture_send(SOCKET socket,const char *data,int length,int flags) {
    stop_context *c=stop_write_context;bool targeted=c&&socket==c->send_socket;
    int wanted=targeted&&length>1024?1024:length;
    int result=send(socket,data,wanted,flags);
#else
static ssize_t stop_fixture_send(int socket,const void *data,size_t length,int flags) {
    stop_context *c=stop_write_context;bool targeted=c&&socket==c->send_socket;
    size_t wanted=targeted&&length>1024?1024:length;
    ssize_t result=send(socket,data,wanted,flags);
#endif
    int error=stop_socket_error();
    if(targeted) {
        atomic_fetch_add_explicit(&c->send_calls,1,memory_order_relaxed);
        if(result>0)atomic_fetch_add_explicit(&c->sent_bytes,(size_t)result,memory_order_relaxed);
        bool partial=result>0&&(size_t)result<(size_t)length;
        if(partial)c->positive_partial=true;
        int observed=0;
        /* macOS refuses a nonblocking send outright (EAGAIN, no partial write)
           while free space is below SO_SNDLOWAT, so a would-block after any
           earlier accepted bytes is real backpressure too. */
        if(result<0&&(c->positive_partial||atomic_load_explicit(&c->sent_bytes,memory_order_relaxed)>0)&&stop_would_block(error))observed=1;
        else if(partial) {
            int writable=stop_write_probe(socket);
            if(writable<0)atomic_store_explicit(&c->probe_failed,true,memory_order_release);
            else if(writable==0)observed=2;
        }
        if(observed&&!atomic_load_explicit(&c->ready,memory_order_relaxed)) {
            atomic_store_explicit(&c->backpressure,observed,memory_order_relaxed);
            atomic_store_explicit(&c->ready,true,memory_order_release);
        }
    }
    /* Preserve the real send result and its error even when the observation
       calls select/poll. Production retries still see the actual SDK cause. */
    stop_restore_socket_error(error);return result;
}
static int stop_buffer(freak_native_socket socket,int option,const char *label) {
    int amount=1024,actual=0;
#ifdef _WIN32
    int length=sizeof(actual);
#else
    socklen_t length=sizeof(actual);
#endif
    if(setsockopt(socket,SOL_SOCKET,option,(const char *)&amount,sizeof(amount))!=0) {
        fprintf(stderr,"STOP_SETUP %s setsockopt error=%d\n",label,stop_socket_error());REQUIRE(false);
    }
    if(getsockopt(socket,SOL_SOCKET,option,(char *)&actual,&length)!=0) {
        fprintf(stderr,"STOP_SETUP %s getsockopt error=%d\n",label,stop_socket_error());REQUIRE(false);
    }
    if(length!=sizeof(actual)||actual<=0) {
        fprintf(stderr,"STOP_SETUP %s invalid_buffer=%d size=%u\n",label,actual,(unsigned)length);REQUIRE(false);
    }
    return actual;
}
static void stop_setup_failure(stop_context *c,const char *reason) {
    fprintf(stderr,"STOP_SETUP %s ready=%d completed=%d probe_failed=%d backpressure=%d send_calls=%zu sent_bytes=%zu send_buffer=%d receive_buffer=%d\n",
        reason,atomic_load_explicit(&c->ready,memory_order_acquire),atomic_load_explicit(&c->completed,memory_order_acquire),
        atomic_load_explicit(&c->probe_failed,memory_order_acquire),atomic_load_explicit(&c->backpressure,memory_order_relaxed),
        atomic_load_explicit(&c->send_calls,memory_order_relaxed),atomic_load_explicit(&c->sent_bytes,memory_order_relaxed),
        atomic_load_explicit(&c->send_buffer,memory_order_relaxed),c->receive_buffer);
    REQUIRE(false);
}
static void stop_work(stop_context *c) {
    c->request=H(next_request)(c->server);
    if(c->writing) {
        REQUIRE(!H(request_status)(c->request));freak_http_request *r=freak_http_require_request(c->request);
        atomic_store_explicit(&c->send_buffer,stop_buffer(r->socket,SO_SNDBUF,"sender"),memory_order_relaxed);c->send_socket=r->socket;
        int64_t b=freak_byte_buffer_with_capacity(8388608);freak_byte_buffer_record *buffer=freak_byte_buffer_require(b,"stop-write");memset(buffer->data,'x',8388608);buffer->length=8388608;
        stop_write_context=c;c->sent=H(send_bytes)(c->request,b);
        atomic_store_explicit(&c->completed,true,memory_order_release);
        stop_write_context=NULL;freak_byte_buffer_release(b);
    }
    atomic_store_explicit(&c->completed,true,memory_order_release);
}
#ifdef _WIN32
static DWORD WINAPI accept_thread(LPVOID p) { stop_work(p);return 0; }
#else
static void *accept_thread(void *p) { stop_work(p);return NULL; }
#endif
static void stop_tests(void) {
    for(int reading=0;reading<3;reading++) {
        stop_context c={0};c.server=H(open)(0);c.writing=reading==2;
        atomic_init(&c.ready,false);atomic_init(&c.completed,false);atomic_init(&c.probe_failed,false);
        atomic_init(&c.send_calls,0);atomic_init(&c.sent_bytes,0);atomic_init(&c.send_buffer,0);atomic_init(&c.backpressure,0);
        REQUIRE(H(status)(c.server)==0);
        if(c.writing)H(set_limits)(c.server,8192,32768,100,8388608);
        freak_native_socket client=FREAK_INVALID_NATIVE_SOCKET;
        if(reading) { client=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);REQUIRE(client!=FREAK_INVALID_NATIVE_SOCKET);c.receive_buffer=stop_buffer(client,SO_RCVBUF,"receiver");struct sockaddr_in a={0};a.sin_family=AF_INET;a.sin_port=htons(H(local_port)(c.server));a.sin_addr.s_addr=htonl(INADDR_LOOPBACK);REQUIRE(connect(client,(struct sockaddr *)&a,sizeof(a))==0);const char *wire=c.writing?"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n":"GET /";REQUIRE(send(client,wire,(int)strlen(wire),0)==(int)strlen(wire)); }
#ifdef _WIN32
        HANDLE thread=CreateThread(NULL,0,accept_thread,&c,0,NULL);REQUIRE(thread);Sleep(30);
#else
        pthread_t thread;REQUIRE(pthread_create(&thread,NULL,accept_thread,&c)==0);freak_time_sleep(30);
#endif
        if(c.writing) {
            /* Responses are queued: send returns once the socket pushes back,
               and the unsent tail waits in the event loop. stop/close must
               still end promptly and drop it without retaining anything. */
            uint64_t limit=freak_command_now_ms()+2000;
            while(!atomic_load_explicit(&c.ready,memory_order_acquire)||!atomic_load_explicit(&c.completed,memory_order_acquire)) {
                if(atomic_load_explicit(&c.probe_failed,memory_order_acquire))stop_setup_failure(&c,"writability_probe_failed");
                if(freak_command_now_ms()>=limit)stop_setup_failure(&c,"backpressure_deadline");
                freak_time_sleep(1);
            }
            REQUIRE(H(live_connections)()==1);
        }
        uint64_t start=freak_command_now_ms();H(stop)(c.server);
#ifdef _WIN32
        REQUIRE(WaitForSingleObject(thread,1000)==WAIT_OBJECT_0);CloseHandle(thread);
#else
        REQUIRE(pthread_join(thread,NULL)==0);
#endif
        uint64_t elapsed=freak_command_now_ms()-start;
        int64_t request_status=H(request_status)(c.request),expected_status=c.writing?0:503,server_status=H(status)(c.server);
        if(elapsed>=500||request_status!=expected_status||server_status!=1||(c.writing&&!c.sent)) {
            __auto_type error=H(request_error)(c.request);freak_word message=view(error);
            fprintf(stderr,"STOP_CHECK reading=%d writing=%d elapsed_ms=%llu request_status=%lld expected_status=%lld server_status=%lld sent=%d error=%.*s\n",
                reading,c.writing,(unsigned long long)elapsed,(long long)request_status,(long long)expected_status,(long long)server_status,c.sent,(int)message.length,message.data);
            drop(error);fflush(stderr);
        }
        REQUIRE(elapsed<500);
        REQUIRE(request_status==expected_status);
        REQUIRE(server_status==1);
        if(c.writing)REQUIRE(c.sent);
        if(client!=FREAK_INVALID_NATIVE_SOCKET) freak_tcp_socket_native_close(client);
        H(request_release)(c.request);H(close)(c.server);base();
    }
}
static size_t partial_sends,send_failures;
#if defined(__linux__)
ssize_t __real_send(int,const void *,size_t,int);
ssize_t __wrap_send(int fd,const void *p,size_t n,int flags) { ssize_t r=__real_send(fd,p,n,flags);if(r>0&&(size_t)r<n)partial_sends++;return r; }
#endif
static bool eq(freak_word word,const char *s) { return word.length==strlen(s)&&!memcmp(word.data,s,word.length); }
/* Live counters alone cannot detect an ever-growing table of dead tickets. */
typedef struct { size_t byte_capacity,byte_slots,json_capacity,json_slots,word_buckets; } pool_snapshot;
static pool_snapshot pools(void) {
    return (pool_snapshot){(size_t)freak_byte_buffer_table_capacity,(size_t)freak_byte_buffer_count,
        freak_json_document_capacity,freak_json_document_slot_count,freak_llvm_owned_bucket_count};
}
static void same_pools(pool_snapshot a,pool_snapshot b,size_t requests) {
    bool stable=a.byte_capacity==b.byte_capacity&&a.byte_slots==b.byte_slots&&
        a.json_capacity==b.json_capacity&&a.json_slots==b.json_slots&&a.word_buckets==b.word_buckets;
    if(!stable) {
        fprintf(stderr,"shared pool changed after request %zu: ByteBuffer cap/slots %zu/%zu -> %zu/%zu, "
            "JSON cap/slots %zu/%zu -> %zu/%zu, LLVM word buckets %zu -> %zu\n",
            requests,a.byte_capacity,a.byte_slots,b.byte_capacity,b.byte_slots,a.json_capacity,a.json_slots,
            b.json_capacity,b.json_slots,a.word_buckets,b.word_buckets);
    }
    REQUIRE(stable);
}
static size_t shared_pool_bytes(pool_snapshot p) {
    return p.byte_capacity*sizeof(*freak_byte_buffers)+p.json_capacity*sizeof(*freak_json_documents)+
        p.word_buckets*sizeof(*freak_llvm_owned_buckets);
}
static void response_size(int64_t request,int status) {
    REQUIRE(H(response_status)(request,status));
    REQUIRE(H(response_header)(request,W("X-Response-Size"),W("verified")));
    __auto_type query=H(request_query)(request);freak_word q=view(query);
    size_t length=freak_http_require_request(request)->limits.body+1;REQUIRE(length>=2);
    if(eq(q,"bad-text")) {
        REQUIRE(status==205);REQUIRE(!H(send_text)(request,W("\xff")));
        __auto_type error=H(request_error)(request);REQUIRE(eq(view(error),"text response requires NUL-free UTF-8"));drop(error);
    }
    if(eq(q,"bad-bytes")) {
        REQUIRE(status==205);int64_t bad=freak_byte_buffer_new();freak_byte_buffer_write_byte(bad,256);
        REQUIRE(!H(send_bytes)(request,bad));
        __auto_type error=H(request_error)(request);REQUIRE(eq(view(error),"response ByteBuffer has a pending error"));drop(error);
        freak_byte_buffer_release(bad);
    }
    int sent;
    if(eq(q,"bytes")||eq(q,"bad-bytes")) {
        int64_t body=freak_byte_buffer_with_capacity((int64_t)length);freak_byte_buffer_record *buffer=freak_byte_buffer_require(body,"response-size fixture");
        memset(buffer->data,'x',length);buffer->data[0]=0;buffer->data[1]=255;buffer->length=length;
        sent=H(send_bytes)(request,body);REQUIRE(freak_byte_buffer_length(body)==(int64_t)length);freak_byte_buffer_release(body);
    } else {
        char *body=malloc(length+1);REQUIRE(body);memset(body,'x',length);body[length]=0;
        sent=H(send_text)(request,W(body));free(body);
    }
    drop(query);
    if(status==205)REQUIRE(sent);
    else {
        REQUIRE(!sent);__auto_type error=H(request_error)(request);REQUIRE(eq(view(error),"response body exceeds configured limit"));drop(error);
        REQUIRE(H(send_text)(request,W("recovered")));
    }
}
static void service(const char *profile) {
    int initial_fds=fds();int64_t server=H(open)(0);REQUIRE(H(status)(server)==0);
    bool tight=!strcmp(profile,"tight"),keepalive=!strcmp(profile,"keepalive");
    if(tight) { H(set_limits)(server,128,512,8,64);H(set_chunk_limits)(server,64,64);H(set_timeouts)(server,220,260,120); }
    else H(set_timeouts)(server,1200,5000,1000);
    /* The classic corpora read every response to EOF: one request per
       connection. The keep-alive corpus keeps connections, with a small idle
       window, five requests per connection and a 64-connection cap. */
    if(keepalive) { H(set_keep_alive)(server,400,5);H(set_max_connections)(server,64); }
    else H(set_keep_alive)(server,1000,0);
    printf("PORT %lld\n",(long long)H(local_port)(server));fflush(stdout);
    size_t requests=0,baseline_retained=0,pool_checks=0;pool_snapshot warmed={0};bool quit=false,baseline_taken=false;int listener_fds=-2;
    while(!quit) {
        int64_t request=H(next_request)(server);
        /* Queued requests stay bounded by the connection cap even when their
           connections are gone (rejections hold memory until dispatched). */
        { freak_http_server *native=freak_http_require_server(server);size_t queued=0;
          for(freak_http_request *q=native->ready_head;q;q=q->ready_next)queued++;
          REQUIRE(queued<=2*native->max_connections); }
        if(!H(request_status)(request)) {
            __auto_type method=H(request_method)(request),path=H(request_path)(request),target=H(request_target)(request),query=H(request_query)(request);
            freak_word p=view(path),m=view(method);bool sent=true;
            if(eq(p,"/stop")) { quit=true;sent=H(send_text)(request,W("stopped")); }
            else if(eq(p,"/health")) {
                if(!eq(m,"GET")&&!eq(m,"HEAD")) { REQUIRE(H(response_status)(request,405));REQUIRE(H(response_header)(request,W("Allow"),W("GET, HEAD")));sent=H(send_text)(request,W("")); }
                else sent=H(send_text)(request,W("healthy"));
            } else if(p.length>7&&!memcmp(p.data,"/hello/",7)) {
                int64_t b=bytes(p.data+7,p.length-7);sent=H(send_bytes)(request,b);freak_byte_buffer_release(b);
            } else if(eq(p,"/peer")) {
                __auto_type ip=H(request_peer_ip)(request);freak_word v=view(ip);char text[96];
                int n=snprintf(text,sizeof(text),"%.*s %lld",(int)v.length,(const char *)v.data,(long long)H(request_peer_port)(request));
                drop(ip);int64_t b=bytes((const unsigned char *)text,(size_t)n);sent=H(send_bytes)(request,b);freak_byte_buffer_release(b);
            } else if(eq(p,"/file-small")) {
                const char *file=getenv("FREAK_HTTP_TEST_SMALL_FILE");REQUIRE(file);sent=H(send_file)(request,W(file));
            } else if(eq(p,"/file-dated16")||eq(p,"/file-full-count")||eq(p,"/file-full-bytes")) {
                /* Validators and Content-Range must survive a response header
                   array that grows, and a header budget that is already spent. */
                const char *file=getenv("FREAK_HTTP_TEST_FILE");REQUIRE(file);char name[32];
                if(eq(p,"/file-dated16")) {
                    REQUIRE(H(response_header)(request,W("Last-Modified"),W("Sun, 06 Nov 1994 08:49:37 GMT")));
                    for(int i=0;i<15;i++) { snprintf(name,sizeof(name),"X-Pad-%d",i);REQUIRE(H(response_header)(request,W(name),W("p"))); }
                } else if(eq(p,"/file-full-count")) {
                    for(int i=0;;i++) { snprintf(name,sizeof(name),"X-C%d",i);if(!H(response_header)(request,W(name),W("1")))break; }
                } else {
                    static char big[4001];memset(big,'b',4000);big[4000]=0;int i=0;
                    for(;;i++) { snprintf(name,sizeof(name),"X-B%d",i);if(!H(response_header)(request,W(name),W(big)))break; }
                    for(;;i++) { snprintf(name,sizeof(name),"X-S%d",i);if(!H(response_header)(request,W(name),W("s")))break; }
                }
                sent=H(send_file)(request,W(file));
            } else if(eq(p,"/file-big")) {
                const char *file=getenv("FREAK_HTTP_TEST_BIG_FILE");REQUIRE(file);sent=H(send_file)(request,W(file));
            } else if(eq(p,"/file")||eq(p,"/file-missing")||eq(p,"/file-dir")) {
                /* Streamed file responses bypass the buffered-body cap; a file
                   that cannot be opened leaves the request answerable. */
                const char *file=getenv("FREAK_HTTP_TEST_FILE");REQUIRE(file);char missing[4096];snprintf(missing,sizeof(missing),"%s.missing",file);
                bool real=eq(p,"/file");const char *target=real?file:eq(p,"/file-missing")?missing:".";
                if(real) REQUIRE(H(response_header)(request,W("Content-Type"),W("application/zip")));
                sent=H(send_file)(request,W(target));
                if(!real) {
                    REQUIRE(!sent);__auto_type error=H(request_error)(request);REQUIRE(view(error).length>0);
                    if(eq(p,"/file-missing")) REQUIRE(eq(view(error),"cannot open response file"));
                    drop(error);REQUIRE(H(response_status)(request,404));sent=H(send_text)(request,W("no file"));
                }
            } else if(eq(p,"/echo")) {
                int64_t b=H(request_body)(request);sent=H(send_bytes)(request,b);freak_byte_buffer_release(b);
            } else if(eq(p,"/header-bytes")) {
                int64_t index=H(request_header_find)(request,W("X-Binary"),0);REQUIRE(index>=0);int64_t b=H(request_header_value_bytes)(request,index);sent=H(send_bytes)(request,b);freak_byte_buffer_release(b);
            } else if(eq(p,"/json")) {
                int64_t b=H(request_body)(request),d=J(parse_bytes)(b);freak_byte_buffer_release(b);
                if(!J(ok)(d)) { REQUIRE(H(response_status)(request,400));sent=H(send_text)(request,W("invalid JSON")); }
                else { int64_t root=J(root)(d),name=J(kind)(d,root)==6?J(object_get)(d,root,W("name")):0;
                    if(J(kind)(d,root)!=6||J(kind)(d,name)!=4) { REQUIRE(H(response_status)(request,422));sent=H(send_text)(request,W("name must be a string")); }
                    else { b=J(serialize_bytes)(d);REQUIRE(H(response_header)(request,W("Content-Type"),W("application/json")));sent=H(send_bytes)(request,b);freak_byte_buffer_release(b); }
                } J(release)(d);
            } else if(eq(p,"/inspect")) {
                char output[1024];size_t n=0;freak_word q=view(query);n+=(size_t)snprintf(output+n,sizeof(output)-n,"query=%.*s\n",(int)q.length,q.data);
                for(int64_t i=H(request_header_find)(request,W("X-Repeat"),0);i>=0;i=H(request_header_find)(request,W("x-repeat"),i+1)) {
                    __auto_type name=H(request_header_name)(request,i),value=H(request_header_value)(request,i);freak_word v=view(value);REQUIRE(eq(view(name),"x-repeat"));
                    n+=(size_t)snprintf(output+n,sizeof(output)-n,"%lld:%.*s\n",(long long)H(request_header_is_trailer)(request,i),(int)v.length,v.data);drop(name);drop(value);
                    int64_t raw=H(request_header_value_bytes)(request,i);REQUIRE(freak_byte_buffer_length(raw)==(int64_t)v.length);freak_byte_buffer_release(raw);
                } int64_t b=bytes(output,n);sent=H(send_bytes)(request,b);freak_byte_buffer_release(b);
            } else if(eq(p,"/unsafe")) {
                REQUIRE(!H(response_header)(request,W("bad\r\nname"),W("x")));REQUIRE(!H(response_header)(request,W("X"),W("a\r\nInjected: yes")));
                const char *framing[]={"Content-Length","Transfer-Encoding","Connection","Trailer","Upgrade","Keep-Alive","Proxy-Connection"};
                for(size_t i=0;i<sizeof(framing)/sizeof(*framing);i++) REQUIRE(!H(response_header)(request,W(framing[i]),W("x")));
                REQUIRE(!H(response_status)(request,100));REQUIRE(H(response_header)(request,W("X-Safe"),W("yes")));sent=H(send_text)(request,W("safe"));
            } else if(eq(p,"/response-size/205")) response_size(request,205);
            else if(eq(p,"/response-size/200")) response_size(request,200);
            else if(eq(p,"/response-size/204")) response_size(request,204);
            else if(eq(p,"/response-size/304")) response_size(request,304);
            else if(eq(p,"/large")) {
                freak_http_request *native=freak_http_require_request(request);int amount=1024;setsockopt(native->socket,SOL_SOCKET,SO_SNDBUF,(const char *)&amount,sizeof(amount));
                int64_t b=freak_byte_buffer_with_capacity(262144);freak_byte_buffer_record *r=freak_byte_buffer_require(b,"large fixture");for(size_t i=0;i<262144;i++)r->data[i]=(unsigned char)((i*17+3)&255);r->length=262144;sent=H(send_bytes)(request,b);freak_byte_buffer_release(b);
            } else if(eq(p,"/slow")) { freak_time_sleep(150);sent=H(send_text)(request,W("slow")); }
            else if(eq(p,"/retained")) { char body[32];snprintf(body,sizeof(body),"%lld",(long long)H(retained_bytes)());sent=H(send_text)(request,W(body)); }
            else if(eq(p,"/empty")) sent=H(send_text)(request,W(""));
            else if(eq(p,"/204")) { REQUIRE(H(response_status)(request,204));sent=H(send_text)(request,W("ignored")); }
            else if(eq(p,"/205")) {
                REQUIRE(H(response_status)(request,205));
                if(eq(view(query),"bytes")) { int64_t b=H(request_body)(request);sent=H(send_bytes)(request,b);freak_byte_buffer_release(b); }
                else sent=H(send_text)(request,W("ignored"));
            }
            else if(eq(p,"/304")) { REQUIRE(H(response_status)(request,304));sent=H(send_text)(request,W("ignored")); }
            else { REQUIRE(H(response_status)(request,404));sent=H(send_text)(request,W("missing")); }
            if(!sent) send_failures++;
            /* Every getter is an independent owner and may outlive its request. */
            int64_t lease=H(request_body)(request);size_t length=freak_byte_buffer_require(lease,"lease")->length;
            H(request_release)(request);REQUIRE(freak_byte_buffer_length(lease)==(int64_t)length);freak_byte_buffer_release(lease);
            REQUIRE(view(path).length==p.length&&view(method).length==m.length);drop(method);drop(path);drop(target);drop(query);
        } else {
            /* Failed tickets expose status/error only, never a body. This
               covers both parser errors with no body and incomplete bodies. */
            REQUIRE(!freak_http_require_request(request)->body);
            H(request_release)(request);
        }
        requests++;
        REQUIRE(H(live_requests)()==0&&H(live_servers)()==1);
        REQUIRE(!freak_c_owned_word_count&&!freak_llvm_owned_count&&!freak_json_live_documents&&!freak_json_live_nodes);
        /* Socket, descriptor and byte ownership are exact whenever no
           connection is still open and no request is queued: an open one may
           be finishing a queued write or (keep-alive) parsing its next request
           body, and a queued rejection outlives its closed connection. */
        if(!H(live_connections)()&&!freak_http_require_server(server)->ready_head) {
            REQUIRE(!freak_byte_buffer_live_count&&H(live_sockets)()==1);
            if(listener_fds==-2) listener_fds=fds();
            REQUIRE(fds()==listener_fds);
            if(requests>=20&&!baseline_taken) { baseline_retained=H(retained_bytes)();baseline_taken=true; }
            else if(baseline_taken) REQUIRE((size_t)H(retained_bytes)()==baseline_retained);
        }
        /* By 512 requests JSON, binary, malformed and large-body paths have all
           run; table sizes must then stay flat through the remaining soak. */
        if(requests==512) warmed=pools();
        if(requests>512) { same_pools(warmed,pools(),requests);pool_checks++; }
    }
    H(stop)(server);H(close)(server);base();REQUIRE(fds()==initial_fds);
    pool_snapshot final=pools();
    printf("REPORT %zu %zu %zu %lld %d %zu %zu %zu %zu %zu %zu %zu\n",requests,partial_sends,send_failures,(long long)H(retained_bytes)(),fds(),
        pool_checks,shared_pool_bytes(final),final.byte_capacity,final.byte_slots,final.json_capacity,final.json_slots,final.word_buckets);fflush(stdout);
}
static long process_id(void) {
#ifdef _WIN32
    return (long)GetCurrentProcessId();
#else
    return (long)getpid();
#endif
}
/* Keep this worker busy, so the next connections must go to the others. */
static void hold_worker(void) {
#ifdef _WIN32
    Sleep(40);
#else
    struct timespec pause={0,40*1000*1000};while(nanosleep(&pause,&pause)!=0&&errno==EINTR) {}
#endif
}
/* Three worker processes share one listener. /worker names the process that
   answered, /crash ends a non-first worker abruptly (it must be replaced),
   /stop stops the first process, which stops every worker in close. */
static void workers(void) {
    int64_t server=H(open)(0);REQUIRE(H(status)(server)==0);
    H(set_workers)(server,3);H(set_keep_alive)(server,1000,0);H(set_timeouts)(server,1200,5000,1000);
    int64_t index=H(worker_index)(server);
    if(!index) { printf("PORT %lld\n",(long long)H(local_port)(server));fflush(stdout); }
    size_t requests=0;
    for(;;) {
        int64_t request=H(next_request)(server);index=H(worker_index)(server);
        if(H(request_status)(request)) { int64_t status=H(request_status)(request);H(request_release)(request);if(status==503)break;continue; }
        __auto_type path=H(request_path)(request);freak_word p=view(path);bool quit=false;
        if(eq(p,"/worker")||eq(p,"/worker-hold")) { if(eq(p,"/worker-hold")) hold_worker();char body[64];snprintf(body,sizeof(body),"%lld %ld",(long long)index,process_id());REQUIRE(H(send_text)(request,W(body))); }
        else if(eq(p,"/crash")&&index) { char body[32];snprintf(body,sizeof(body),"bye %lld",(long long)index);REQUIRE(H(send_text)(request,W(body)));drop(path);H(request_release)(request);fflush(stdout);_exit(3); }
        else if(eq(p,"/stop")) { if(index) hold_worker();REQUIRE(H(send_text)(request,W(index?"child":"stopped")));quit=!index; }
        else { REQUIRE(H(response_status)(request,404));REQUIRE(H(send_text)(request,W("missing"))); }
        drop(path);H(request_release)(request);requests++;
        if(quit)break;
    }
    bool first=!index;
    H(stop)(server);H(close)(server);base();
    if(first) { printf("REPORT %zu\n",requests);fflush(stdout); }
}
int main(int argc,char **argv) {
    REQUIRE(argc==2);
    if(!strcmp(argv[1],"workers")) {workers();return 0;}
    if(!strcmp(argv[1],"bind")) {bind_tests();stop_tests();return 0;}
    if(!strcmp(argv[1],"normal")||!strcmp(argv[1],"tight")||!strcmp(argv[1],"keepalive")) {service(argv[1]);return 0;}
    int64_t s=H(open)(0);
    if(!strcmp(argv[1],"stale")) {H(close)(s);s=H(open)(0);H(status)(s-(INT64_C(1)<<32));return 8;}
    if(!strcmp(argv[1],"double")) {H(close)(s);H(close)(s);return 8;}
    if(!strcmp(argv[1],"foreign")) {H(status)(freak_byte_buffer_new());return 8;}
    if(!strcmp(argv[1],"wrong-domain")) {H(request_status)(s);return 8;}
    if(!strcmp(argv[1],"live-audit"))return 0;
    if(!strcmp(argv[1],"stale-request")) {H(stop)(s);int64_t r=H(next_request)(s);H(request_release)(r);r=H(next_request)(s);H(request_status)(r-(INT64_C(1)<<32));return 8;}
    if(!strcmp(argv[1],"double-request")) {H(stop)(s);int64_t r=H(next_request)(s);H(request_release)(r);H(request_release)(r);return 8;}
    if(!strcmp(argv[1],"invalid-limits")) {H(set_limits)(s,1,1,1,1);return 8;}
    return 9;
}
'''

def run(command, **kwargs):
    return subprocess.run(command, capture_output=True, timeout=60, **kwargs)

class Server:
    def __init__(self, exe: Path, profile: str, env: dict[str, str], progress: HttpProgress | None = None):
        self.progress=progress
        self.checkpoint('server-start',profile)
        self.process=subprocess.Popen([str(exe),profile],stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env)
        assert self.process.stdout is not None
        if os.name != 'nt':
            assert select.select([self.process.stdout],[],[],5)[0], 'server did not start'
        line=self.process.stdout.readline()
        assert line.startswith(b'PORT '),(line,self.process.poll())
        self.port=int(line.split()[1]);self.cases=0;self.env=env
    def checkpoint(self, phase: str, fixture: str | None = None, *, case: int | None = None):
        if self.progress is not None:self.progress.stage(phase,fixture,case=case)
    def connect(self):
        try:s=socket.create_connection(('127.0.0.1',self.port),timeout=4)
        except ConnectionRefusedError as error:
            # A refused connect means the server is gone: say how it ended.
            code=self.process.poll();tail=b''
            if code is not None and self.process.stderr is not None:tail=self.process.stderr.read()[-2000:]
            raise AssertionError(f'server refused a connection (exit status {code}): {tail!r}') from error
        s.settimeout(4);return s
    def exchange(self, data: bytes, *, split: int|None=None, eof=False, slow=False):
        started=time.monotonic()
        terminal='eof'
        with self.connect() as s:
            if split is None:s.sendall(data)
            else:
                s.sendall(data[:split]);time.sleep(.001);s.sendall(data[split:])
            if eof:s.shutdown(socket.SHUT_WR)
            chunks=[];read_count=0
            while True:
                try: chunk=s.recv(17 if slow else 65536)
                except ConnectionResetError:
                    terminal='reset'
                    break
                if not chunk:break
                chunks.append(chunk);read_count+=len(chunk)
                if slow and read_count<4096:time.sleep(.0001)
        self.cases+=1
        raw=b''.join(chunks)
        try:
            return parse_response(raw)
        except AssertionError as error:
            elapsed_ms=(time.monotonic()-started)*1000
            raise AssertionError(
                f'HTTP exchange {self.cases}: {len(raw)} response bytes before {terminal}, '
                f'{elapsed_ms:.1f} ms elapsed, server exit={self.process.poll()}, '
                f'request_bytes={len(data)}, split={split}, half_closed={eof}'
            ) from error
    def stop(self):
        self.exchange(request('/stop',headers=[('Connection','close')]))
        out,err=self.process.communicate(timeout=5)
        assert self.process.returncode==0 and not err,(self.process.returncode,out,err)
        assert out.startswith(b'REPORT '),out
        return list(map(int,out.split()[1:]))
    def abort(self):
        if self.process.poll() is None:self.process.kill()
        return self.process.communicate(timeout=5)

def request(path='/',method='GET',body=b'',headers=(),version='HTTP/1.1'):
    fields=[('Host','localhost'),*headers]
    if body and not any(k.lower() in ('content-length','transfer-encoding') for k,v in fields):fields.append(('Content-Length',str(len(body))))
    return f'{method} {path} {version}\r\n'.encode()+b''.join(f'{k}: {v}\r\n'.encode() for k,v in fields)+b'\r\n'+body

def parse_response(raw: bytes):
    assert b'\r\n\r\n' in raw,raw
    headers,body=raw.split(b'\r\n\r\n',1);lines=headers.split(b'\r\n');status=int(lines[0].split()[1]);fields={}
    for line in lines[1:]:
        k,v=line.split(b':',1);key=k.lower();assert key not in fields,(key,raw);fields[key]=v.strip()
    assert fields[b'connection']==b'close',fields
    assert b'transfer-encoding' not in fields,fields
    return status,fields,body

def assert_response(result,status,body=None,*,head=False):
    actual,headers,payload=result;assert actual==status,(status,result)
    if body is not None:assert payload==body,('body bytes differ',len(body),len(payload),hashlib.sha256(body).hexdigest(),hashlib.sha256(payload).hexdigest(),status)
    if status==204:assert b'content-length' not in headers and payload==b'',result
    elif status==205:assert headers[b'content-length']==b'0' and payload==b'',result
    elif head or status==304:assert not payload,result
    else:assert int(headers[b'content-length'])==len(payload),result
    return headers

ERROR_BODIES = {400:b'Bad Request\n',408:b'Request Timeout\n',413:b'Content Too Large\n',414:b'URI Too Long\n',417:b'Expectation Failed\n',431:b'Request Header Fields Too Large\n',501:b'Not Implemented\n',505:b'HTTP Version Not Supported\n'}

def assert_rejection(result,status,*,head=False):
    expected=ERROR_BODIES[status]
    headers=assert_response(result,status,b'' if head else expected,head=head)
    assert headers[b'content-length']==str(len(expected)).encode(),result
    return headers

def absolute_deadline_probe(client,*,head=False):
    """Keep progress at 50ms intervals and preserve the actual timeout reply."""
    started=time.monotonic()
    for i in range(10):
        try:client.sendall(b'a')
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):break
        # Read when the response arrives. Sending again after the peer closes
        # can abort the local connection before its queued reply is consumed.
        if select.select([client],[],[],.05)[0]:break
    out=b''
    while True:
        try:chunk=client.recv(4096)
        except (ConnectionResetError,ConnectionAbortedError):break
        if not chunk:break
        out+=chunk
    # Closure alone is never success: exact wire/body and elapsed-time checks
    # still run, including when a known closed-connection exception occurred.
    assert_rejection(parse_response(out),408,head=head)
    assert time.monotonic()-started<.8

def reset_content_corpus(s:Server):
    s.checkpoint('response-framing','reset-content-205')
    binary=b'A\0\xff\xc3\xa9\xf0\x9f\x9a\x80B'
    for method in ('GET','HEAD'):
        # The application supplies nonempty text, nonempty binary, or no bytes.
        for path,body in (('/205',b''),('/205?bytes',binary),('/205?bytes',b'')):
            assert_response(s.exchange(request(path,method,body)),205,b'',head=method=='HEAD')

def response_size_corpus(s:Server,limit:int):
    s.checkpoint('response-framing','oversized-omitted-and-checked-bodies')
    for method in ('GET','HEAD'):
        for status in (205,200,204,304):
            for kind in ('text','bytes'):
                # Response bodies are generated in the application, independently
                # of an admitted empty request, at exactly configured limit+1.
                body=b'recovered' if status==200 and method=='GET' else b''
                headers=assert_response(s.exchange(request(f'/response-size/{status}?{kind}',method)),status,body,head=method=='HEAD')
                assert headers[b'x-response-size']==b'verified',headers
                if status not in (204,205):assert headers[b'content-length']==b'9',headers
        # Omitted205 bodies still pass through Word/ByteBuffer validation.
        for kind in ('bad-text','bad-bytes'):
            headers=assert_response(s.exchange(request(f'/response-size/205?{kind}',method)),205,b'',head=method=='HEAD')
            assert headers[b'x-response-size']==b'verified',headers
        # The response exception must never admit oversized inbound bodies.
        assert_rejection(s.exchange(request('/response-size/205?text',method,headers=[('Content-Length',str(limit+1))])),413,head=method=='HEAD')

def head_rejection_corpus(s:Server):
    s.checkpoint('parser-rejections','incomplete-head-token')
    # llhttp recognizes the final D before accepting the method delimiter.
    # Incomplete or invalid tokens still receive the ordinary 400 body.
    for wire in (b'H',b'HE',b'HEA',b'HEAD',b'HEADX',b'HEAD\t',b'HEAD\r',b'HEAD\n',b'h'):
        assert_rejection(s.exchange(wire,eof=True),400)
    for split in range(1,5):
        assert_rejection(s.exchange(b'HEAD ',split=split,eof=True),400,head=True)
    assert_rejection(s.exchange(b'HEAD ',eof=True),400,head=True)
    missing=request('/health','HEAD').replace(b'Host: localhost\r\n',b'')
    # Every split around the token and separating space confirms the same HEAD.
    for split in range(1,6):assert_rejection(s.exchange(missing,split=split,eof=True),400,head=True)
    s.checkpoint('parser-rejections','confirmed-head-controls')
    bad=[(missing,400),
         (request('/health','HEAD').replace(b'localhost',b'a b'),400),
         (request('/health','HEAD',headers=[('Host','duplicate')]),400),
         (request('/health','HEAD').replace(b'\r\n\r\n',b'\r\nX : a\r\n\r\n'),400),
         (request('/health','HEAD').replace(b'\r\n\r\n',b'\r\nX: a\r\n folded\r\n\r\n'),400),
         (request('/health','HEAD',headers=[('Content-Length','0'),('Content-Length','0')]),400),
         (request('/health','HEAD',headers=[('Content-Length','2')])+b'a',400),
         (request('/health','HEAD',headers=[('Content-Length','1048577')]),413),
         (request('/health','HEAD',headers=[('Expect','unrecognized')]),417),
         (request('/health','HEAD',headers=[('Content-Encoding','gzip')]),501),
         (request('/health','HEAD',version='HTTP/2.0'),505)]
    for case,(wire,status) in enumerate(bad):
        method='GET'
        try:
            control=s.exchange(b'GET'+wire[4:],eof=True)
            assert_rejection(control,status)
            method='HEAD'
            headers=assert_rejection(s.exchange(wire,eof=True),status,head=True)
            assert headers[b'content-length']==control[1][b'content-length'],(wire,headers,control)
        except (AssertionError,OSError) as error:
            s.checkpoint('parser-rejections','confirmed-head-controls',case=case)
            raise AssertionError(
                f'confirmed HEAD fixture {case} ({method}, expected HTTP {status}): {error}'
            ) from error
    # Reused request slots must clear the confirmed method along with ownership.
    assert_rejection(s.exchange(request('/health').replace(b'Host: localhost\r\n',b'')),400)

def normal_corpus(s:Server,soak:int):
    s.checkpoint('normal-corpus','ordinary-client-and-routing')
    # http.client provides an independent ordinary-client response parser.
    c=http.client.HTTPConnection('127.0.0.1',s.port,timeout=4);c.request('GET','/health');r=c.getresponse();assert r.status==200 and r.read()==b'healthy' and r.getheader('Connection')=='close';c.close();s.cases+=1
    assert_response(s.exchange(request('/hello/Ada')),200,b'Ada')
    assert_response(s.exchange(request('/health',version='HTTP/1.0').replace(b'Host: localhost\r\n',b'')),200,b'healthy')
    assert_response(s.exchange(request('/health',headers=[('Host','duplicate')])),400)
    for host in ('example.com','127.0.0.1:8080','[::1]','[::1]:8080'):
        assert_response(s.exchange(request('/health').replace(b'localhost',host.encode())),200,b'healthy')
    h=assert_response(s.exchange(request('/health','HEAD')),200,b'',head=True);assert h[b'content-length']==b'7'
    h=assert_response(s.exchange(request('/unknown','HEAD')),404,b'',head=True);assert h[b'content-length']==b'7'
    h=assert_response(s.exchange(request('/health','POST')),405,b'');assert h[b'allow']==b'GET, HEAD'
    assert_response(s.exchange(request('/empty')),200,b'')
    assert_response(s.exchange(request('/204')),204,b'')
    assert_response(s.exchange(request('/204','HEAD')),204,b'',head=True)
    reset_content_corpus(s)
    response_size_corpus(s,1048576)
    s.checkpoint('normal-corpus','bodyless-and-header-responses')
    c=http.client.HTTPConnection('127.0.0.1',s.port,timeout=4);c.request('GET','/205');r=c.getresponse();assert r.status==205 and r.reason=='Reset Content' and r.getheader('Content-Length')=='0' and r.read()==b'';c.close();s.cases+=1
    for method in ('GET','HEAD'):
        h=assert_response(s.exchange(request('/304',method)),304,b'',head=method=='HEAD');assert h[b'content-length']==b'7'
    h=assert_response(s.exchange(request('/unsafe')),200,b'safe');assert h[b'x-safe']==b'yes' and b'injected' not in h
    binary=b'A\0\xff\xc3\xa9\xf0\x9f\x9a\x80B'
    assert_response(s.exchange(request('/header-bytes').replace(b'\r\n\r\n',b'\r\nX-Binary: \xff\x80\r\n\r\n')),200,b'\xff\x80')
    fixed=request('/echo','POST',binary)
    chunked=request('/echo','POST',b'5;foo="a\\\"b"\r\n'+binary[:5]+b'\r\n'+f'{len(binary)-5:x}'.encode()+b'\r\n'+binary[5:]+b'\r\n0\r\nX-End: yes\r\n\r\n',headers=[('Transfer-Encoding','chunked')])
    for wire in (fixed,chunked):
        s.checkpoint('normal-corpus','binary-body-splits')
        for split in range(1,len(wire)):assert_response(s.exchange(wire,split=split),200,binary)
    wire=request('/inspect?x=1&x=2%20z','POST',b'1\r\na\r\n0\r\nX-Repeat: third\r\n\r\n',headers=[('Transfer-Encoding','chunked'),('X-Repeat','first'),('X-Repeat','second')])
    assert_response(s.exchange(wire),200,b'query=x=1&x=2%20z\n0:first\n0:second\n1:third\n')
    doc={'name':'é猫🚀','escape':'"\\\n\t','nul':'a\0b','n':9007199254740993}
    body=json.dumps(doc,ensure_ascii=False,separators=(',',':')).encode();wire=request('/json','POST',body,headers=[('Content-Type','application/json')])
    for split in range(1,len(wire)):
        if split%128==1:s.checkpoint('normal-corpus','json-body-splits',case=split)
        response=s.exchange(wire,split=split);h=assert_response(response,200);assert h[b'content-type']==b'application/json';assert json.loads(response[2])==doc
    for body,status in [(b'{',400),(b'[]',422),(b'null',422),(b'{"name":null}',422),(b'{"name":"x","name":"y"}',400),(b'{"name":"\\uD800"}',400),(b'{"name":"a\x00b"}',400),(b'{"name":"\xff"}',400)]:assert_response(s.exchange(request('/json','POST',body)),status)
    # Exactly one message is exposed even when a second request shares the recv.
    s.checkpoint('normal-corpus','message-boundary-and-continue')
    response=s.exchange(request('/health')+request('/hello/second'));assert_response(response,200,b'healthy')
    with s.connect() as client:
        client.sendall(request('/echo','POST',headers=[('Content-Length','3'),('Expect','100-continue')]))
        interim=b''
        while not interim.endswith(b'\r\n\r\n'):interim+=client.recv(1)
        assert interim==b'HTTP/1.1 100 Continue\r\n\r\n',interim
        client.sendall(b'a\0b');out=b''
        while chunk:=client.recv(4096):out+=chunk
        assert_response(parse_response(out),200,b'a\0b');s.cases+=1
    s.checkpoint('normal-corpus','large-partial-send-and-peer-reset')
    large=s.exchange(request('/large'),slow=True);assert_response(large,200,bytes((i*17+3)&255 for i in range(262144)))
    # Peer reset while sending must not kill the listener or retain its socket.
    with s.connect() as client:
        client.sendall(request('/large'));client.setsockopt(socket.SOL_SOCKET,socket.SO_LINGER,struct.pack('ii',1,0))
    time.sleep(.01);assert_response(s.exchange(request('/health')),200,b'healthy')
    for i in range(soak):
        if i%128==0:s.checkpoint('normal-corpus','ownership-soak',case=i)
        if i%4==0:assert_response(s.exchange(request('/echo','POST',binary)),200,binary)
        elif i%4==1:assert_response(s.exchange(request('/json','POST',b'{"name":"soak"}')),200)
        elif i%4==2:assert_response(s.exchange(request('/health')),200,b'healthy')
        else:assert_response(s.exchange(request('/health').replace(b'Host: localhost\r\n',b'')),400)

def invalid_corpus(s:Server):
    head_rejection_corpus(s)
    s.checkpoint('parser-rejections','host-header-and-framing')
    bad=[]
    for host in ('','a,b','a b','user@host','host/path','[::1','[broken]','[::1]:','a:','a:bad','a:65536','-host','a..b','a:0'):
        bad.append((request('/health').replace(b'localhost',host.encode()),400,'Host '+host))
    bad += [(request('/health').replace(b'Host: localhost\r\n',b''),400,'missing Host'),(request('/health',headers=[('host','localhost')]),400,'duplicate equal Host')]
    for wire in (b'GET /health HTTP/1.1\nHost: localhost\n\n',b'GET /health HTTP/1.1\r\nHost: localhost\r\nX: a\r\n folded\r\n\r\n',b'GET /health HTTP/1.1\r\nHost: localhost\r\nX : a\r\n\r\n',b'GET /health HTTP/1.1\r\nHost: localhost\r\nBad(Name: a\r\n\r\n'):
        bad.append((wire,400,'strict header line'))
    for fields in ([('Content-Length','0'),('Content-Length','0')],[('Content-Length','1'),('Content-Length','2')],[('Content-Length','0, 0')],[('Content-Length','+1')],[('Content-Length','-1')],[('Content-Length','18446744073709551616')],[('Content-Length','0'),('Transfer-Encoding','chunked')],[('Transfer-Encoding','chunked'),('Content-Length','0')],[('Transfer-Encoding','chunked'),('Transfer-Encoding','chunked')]):bad.append((request('/echo','POST',headers=fields),400,'ambiguous CL/TE'))
    for te in ('gzip','gzip, chunked','chunked, gzip','chunked, chunked'):bad.append((request('/echo','POST',headers=[('Transfer-Encoding',te)]),None,'unsupported TE'))
    bad += [(request('/echo','POST',headers=[('Content-Encoding','gzip')]),501,'CE'),(request('/health',headers=[('Upgrade','websocket'),('Connection','Upgrade')]),501,'upgrade'),(request('localhost:80','CONNECT'),501,'CONNECT'),(request('*','OPTIONS'),400,'asterisk target'),(request('http://localhost/health'),400,'absolute target'),(request('/bad%zz'),400,'percent'),(request('/bad#x'),400,'fragment'),(b'PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n',None,'HTTP2 preface'),(request('/health',version='HTTP/2.0'),505,'version'),(request('/health',headers=[('Expect','unrecognized')]),417,'expect'),(request('/health',headers=[('Expect','100-continue'),('Expect','100-continue')]),417,'duplicate expect')]
    for wire,status,label in bad:
        response=s.exchange(wire,eof=True)
        if status is None:assert response[0] in (400,501,505),(label,response)
        else:assert_response(response,status)
    for malformed in (b'Z\r\na\r\n0\r\n\r\n',b'1\r\naXX0\r\n\r\n',b'1\r\n',b'1\r\na\r\n',b'0\r\nX: y\r\n',b'10000000000000000\r\n',b'1;foo="unterminated\r\na\r\n0\r\n\r\n'):
        s.checkpoint('parser-rejections','malformed-chunks-and-trailers')
        response=s.exchange(request('/echo','POST',malformed,headers=[('Transfer-Encoding','chunked')]),eof=True);assert response[0] in (400,413),(malformed,response)
    for name in ('Host','Content-Length','Transfer-Encoding','Authorization','Cookie','Connection'):
        wire=request('/echo','POST',f'0\r\n{name}: x\r\n\r\n'.encode(),headers=[('Transfer-Encoding','chunked')]);assert_response(s.exchange(wire),400)
    # Expect is admitted only after the complete header/framing/limit policy.
    for fields,status in [([('Host','duplicate'),('Content-Length','1'),('Expect','100-continue')],400),([('Content-Length','1048577'),('Expect','100-continue')],413)]:assert_response(s.exchange(request('/echo','POST',headers=fields)),status)

def tight_corpus(s:Server):
    s.checkpoint('tight-corpus','size-and-metadata-limits')
    response_size_corpus(s,64)
    assert_response(s.exchange(request('/health')),200,b'healthy')
    assert_response(s.exchange(request('/'+'x'*128)),414)
    assert_response(s.exchange(request('/health',headers=[('X','x'*512)])),431)
    assert_response(s.exchange(request('/health',headers=[('X'+str(i),'x') for i in range(8)])),431)
    assert_response(s.exchange(request('/echo','POST',headers=[('Content-Length','65')])),413)
    # Rejected HEAD keeps the corresponding GET error length at each limit.
    for wire,status in [(request('/'+'x'*128,'HEAD'),414),(request('/health','HEAD',headers=[('X','x'*512)]),431),(request('/health','HEAD',headers=[('X'+str(i),'x') for i in range(8)]),431),(request('/echo','HEAD',headers=[('Content-Length','65')]),413)]:
        assert_rejection(s.exchange(wire),status,head=True)
    assert_response(s.exchange(request('/echo','POST',b'x'*64)),200,b'x'*64)
    # Exact admitted boundaries also pass, preventing limits from overrejecting.
    line=request('/'+'x'*112);assert len(line.split(b'\r\n')[0])+2==128;assert_response(s.exchange(line),404)
    headers=request('/health',headers=[('X','x'*488)]);assert len(headers.split(b'\r\n',1)[1])==512;assert_response(s.exchange(headers),200,b'healthy')
    assert_response(s.exchange(request('/health',headers=[('X'+str(i),'x') for i in range(7)])),200,b'healthy')
    assert_response(s.exchange(request('/echo','POST',b'1\r\na\r\n'*20+b'0\r\n\r\n',headers=[('Transfer-Encoding','chunked')])),200,b'a'*20)
    assert_response(s.exchange(request('/echo','POST',b'0\r\nX: '+b'a'*57+b'\r\n\r\n',headers=[('Transfer-Encoding','chunked')])),200,b'')
    assert_response(s.exchange(request('/echo','POST',b'41\r\n',headers=[('Transfer-Encoding','chunked')])),413)
    assert_response(s.exchange(request('/echo','POST',b'1;'+b'x'*64+b'=v\r\na\r\n0\r\n\r\n',headers=[('Transfer-Encoding','chunked')])),413)
    # Many tiny chunks are bounded by aggregate wire metadata, not decoded body.
    assert_response(s.exchange(request('/echo','POST',b'1\r\na\r\n'*24+b'0\r\n\r\n',headers=[('Transfer-Encoding','chunked')])),413)
    assert_response(s.exchange(request('/echo','POST',b'0\r\nX: '+b'a'*64+b'\r\n\r\n',headers=[('Transfer-Encoding','chunked')])),431)
    assert_response(s.exchange(request('/echo','POST',b'0\r\n'+b'X: a\r\n'*8+b'\r\n',headers=[('Transfer-Encoding','chunked')])),431)
    for wire in (b'GET /health HTTP/1.1\r\nHost:',request('/echo','POST',headers=[('Content-Length','2')])+b'a'):
        s.checkpoint('tight-corpus','idle-deadline')
        started=time.monotonic();assert_response(s.exchange(wire),408);assert time.monotonic()-started<1
    for wire in (b'HEAD ',b'HEAD /health HTTP/1.1\r\nHost:',request('/echo','HEAD',headers=[('Content-Length','2')])+b'a'):
        s.checkpoint('tight-corpus','head-idle-deadline')
        started=time.monotonic();assert_rejection(s.exchange(wire),408,head=True);assert time.monotonic()-started<1
    # Progress beats idle but cannot reset the absolute header/body deadline.
    for method,body in (('GET',False),('POST',True),('HEAD',False),('HEAD',True)):
        s.checkpoint('tight-corpus','absolute-body-deadline' if body else 'absolute-header-deadline')
        with s.connect() as client:
            if body:client.sendall(request('/echo',method,headers=[('Content-Length','20')]))
            else:client.sendall(f'{method} /health HTTP/1.1\r\nX: '.encode())
            absolute_deadline_probe(client,head=method=='HEAD');s.cases+=1
    # Premature fixed-length EOF also rejects without retaining a handler.
    s.checkpoint('tight-corpus','premature-eof')
    assert_response(s.exchange(request('/echo','POST',headers=[('Content-Length','2')])+b'a',eof=True),400)
    assert_rejection(s.exchange(request('/echo','HEAD',headers=[('Content-Length','2')])+b'a',eof=True),400,head=True)

def read_responses(client,count:int,bodyless=False):
    """Read exactly count Content-Length-framed responses from one socket.
    A 304, or any response to HEAD, has no body whatever its Content-Length."""
    buffer=b'';responses=[]
    while len(responses)<count:
        while b'\r\n\r\n' not in buffer:
            chunk=client.recv(65536);assert chunk,(responses,buffer)
            buffer+=chunk
        head,rest=buffer.split(b'\r\n\r\n',1);lines=head.split(b'\r\n');fields={}
        for line in lines[1:]:
            k,v=line.split(b':',1);fields[k.strip().lower()]=v.strip()
        length=0 if bodyless or lines[0].split()[1]==b'304' else int(fields.get(b'content-length',b'0'))
        while len(rest)<length:
            chunk=client.recv(65536);assert chunk,(responses,rest)
            rest+=chunk
        responses.append((int(lines[0].split()[1]),fields,rest[:length]));buffer=rest[length:]
    return responses,buffer

def file_ranges_and_validators(s:Server,expected:bytes):
    """http_send_file: ETag/Last-Modified/Accept-Ranges, 304 for a matching
    If-None-Match or If-Modified-Since, single Range requests as 206/416 and
    If-Range, all on one keep-alive connection so every framing is checked."""
    size=len(expected)
    # The keepalive profile caps a connection at five requests: carry on over
    # a fresh one each time the server announces the close.
    connection={'client':s.connect()}
    try:
        def get(headers=(),method='GET'):
            client=connection['client']
            client.sendall(request('/file',method=method,headers=headers))
            responses,rest=read_responses(client,1,bodyless=method=="HEAD");assert rest==b'',rest
            status,fields,body=responses[0]
            if fields[b'connection']==b'close':
                assert client.recv(1)==b'';client.close();connection['client']=s.connect()
            s.cases+=1;return status,fields,body
        status,fields,body=get()
        assert status==200 and body==expected and fields[b'accept-ranges']==b'bytes',fields
        tag=fields[b'etag'];modified=fields[b'last-modified']
        assert tag.startswith(b'"') and tag.endswith(b'"') and len(tag)>2,tag
        stamp=email.utils.parsedate_to_datetime(modified.decode())
        assert abs(stamp.timestamp()-Path(s.env['FREAK_HTTP_TEST_FILE']).stat().st_mtime)<1.5,(modified,stamp)
        def ranged(spec,first,last,extra=()):
            status,fields,body=get([('Range',spec),*extra])
            assert status==206 and fields[b'content-range']==f'bytes {first}-{last}/{size}'.encode(),(spec,status,fields)
            assert fields[b'content-length']==str(last-first+1).encode() and body==expected[first:last+1],(spec,len(body))
        ranged('bytes=0-99',0,99)
        ranged('bytes=5000000-5000099',5000000,5000099)
        ranged('bytes=5000000-',5000000,size-1)
        ranged('bytes=-10',size-10,size-1)
        ranged(f'bytes=-{size*2}',0,size-1)
        ranged(f'bytes=7-{size*3}',7,size-1)
        ranged('Bytes=3-4',3,4)
        for spec in (f'bytes={size}-',f'bytes={size+5}-{size+9}','bytes=-0'):
            status,fields,body=get([('Range',spec)])
            assert status==416 and fields[b'content-range']==f'bytes */{size}'.encode() and fields[b'content-length']==b'0' and body==b'',(spec,status,fields)
        # Ignored Range headers: the whole file, as 200.
        for spec in ('bytes=0-1,5-6','bytes=5-2','items=0-1','bytes=x-1','bytes=-','bytes=99999999999999999999-'):
            status,fields,body=get([('Range',spec)])
            assert status==200 and body==expected and b'content-range' not in fields,(spec,status,fields)
        # HEAD never ranges; other methods neither.
        status,fields,_=get([('Range','bytes=0-9')],method='HEAD');assert status==200 and fields[b'content-length']==str(size).encode(),fields
        # Conditional GET.
        old=email.utils.format_datetime(stamp-datetime.timedelta(days=1),usegmt=True).encode()
        newer=email.utils.format_datetime(stamp+datetime.timedelta(days=1),usegmt=True).encode()
        asctime=f'{stamp:%a %b} {stamp.day:2d} {stamp:%H:%M:%S %Y}'
        rfc850=stamp.strftime('%A, %d-%b-%y %H:%M:%S GMT')
        for headers in ([('If-None-Match',tag.decode())],[('If-None-Match','"other", '+tag.decode())],[('If-None-Match','W/'+tag.decode())],[('If-None-Match','*')],
                        [('If-Modified-Since',modified.decode())],[('If-Modified-Since',newer.decode())],[('If-Modified-Since',asctime)],[('If-Modified-Since',rfc850)],
                        [('If-None-Match',tag.decode()),('If-Modified-Since',old.decode())],[('If-None-Match',tag.decode()),('Range','bytes=0-1')]):
            status,fields,body=get(headers)
            assert status==304 and body==b'' and fields[b'etag']==tag and fields[b'content-length']==str(size).encode(),(headers,status,fields)
        status,_,_=get([('If-None-Match',tag.decode())],method='HEAD');assert status==304
        for headers in ([('If-None-Match','"other"')],[('If-Modified-Since',old.decode())],[('If-Modified-Since','not a date')],
                        [('If-None-Match','"other"'),('If-Modified-Since',modified.decode())]):
            status,fields,body=get(headers);assert status==200 and body==expected,(headers,status,fields)
        # If-Range: the range only while the tag is current (strong). A date
        # is never a strong validator here, so it always gets the whole file.
        ranged('bytes=0-9',0,9,[('If-Range',tag.decode())])
        for validator in ('"stale"','W/'+tag.decode(),old.decode(),modified.decode()):
            status,fields,body=get([('Range','bytes=0-9'),('If-Range',validator)])
            assert status==200 and body==expected,(validator,status,fields)
        client=connection['client'];client.sendall(request('/health'));responses,_=read_responses(client,1);assert responses[0][2]==b'healthy';s.cases+=1
    finally:
        connection['client'].close()
    with s.connect() as client:
        def fetch(path,headers=()):
            client.sendall(request(path,headers=headers));responses,rest=read_responses(client,1);assert rest==b'',rest
            s.cases+=1;return responses[0]
        # Sixteen application headers fill the first header array: adding the
        # ETag moves it, and the application's Last-Modified still counts.
        status,fields,body=fetch('/file-dated16',[('If-Modified-Since','Sun, 06 Nov 1994 08:49:37 GMT')])
        assert status==304 and fields[b'last-modified']==b'Sun, 06 Nov 1994 08:49:37 GMT' and b'etag' in fields and fields[b'x-pad-14']==b'p',fields
        status,fields,body=fetch('/file-dated16',[('If-Modified-Since','Sat, 05 Nov 1994 08:49:37 GMT')])
        assert status==200 and body==expected,fields
    # A spent header budget (count, then bytes) leaves no room for
    # Content-Range: the whole file goes out as 200 instead of a bare 206/416.
    for path in ('/file-full-count','/file-full-bytes'):
        for spec in ('bytes=0-9',f'bytes={size}-'):
            with s.connect() as client:
                client.sendall(request(path,headers=[('Range',spec),('Connection','close')]));responses,_=read_responses(client,1)
                status,fields,body=responses[0]
                assert status==200 and body==expected and b'content-range' not in fields,(path,spec,status,len(body))
                s.cases+=1
    # A same-length rewrite within one second still changes the ETag: no 304
    # for the old tag, and a resume with the old tag gets the whole new file.
    small=Path(s.env['FREAK_HTTP_TEST_SMALL_FILE']);second=int(time.time())-30
    small.write_bytes(b'AAAA');os.utime(small,ns=(second*10**9+100_000_000,second*10**9+100_000_000))
    with s.connect() as client:
        client.sendall(request('/file-small'));responses,_=read_responses(client,1)
        old_tag=responses[0][1][b'etag'];old_date=responses[0][1][b'last-modified']
        small.write_bytes(b'BBBB');os.utime(small,ns=(second*10**9+700_000_000,second*10**9+700_000_000))
        client.sendall(request('/file-small',headers=[('If-None-Match',old_tag.decode())]));responses,_=read_responses(client,1)
        status,fields,body=responses[0];assert status==200 and body==b'BBBB' and fields[b'etag']!=old_tag,(status,fields,body)
        client.sendall(request('/file-small',headers=[('Range','bytes=0-1'),('If-Range',old_tag.decode())]));responses,_=read_responses(client,1)
        assert responses[0][0]==200 and responses[0][2]==b'BBBB',responses[0]
        # The date did not change, so a dated resume would splice AA + BB.
        client.sendall(request('/file-small',headers=[('Range','bytes=2-3'),('If-Range',old_date.decode())]));responses,_=read_responses(client,1)
        assert responses[0][0]==200 and responses[0][2]==b'BBBB' and responses[0][1][b'last-modified']==old_date,responses[0]
        # Nor does a date ahead of the clock keep the range.
        ahead=int(time.time())+60;os.utime(small,(ahead,ahead))
        date=email.utils.formatdate(ahead,usegmt=True)
        client.sendall(request('/file-small',headers=[('Range','bytes=0-1'),('If-Range',date)]));responses,_=read_responses(client,1)
        assert responses[0][0]==200 and responses[0][2]==b'BBBB' and responses[0][1][b'last-modified']==date.encode(),responses[0]
    s.cases+=5
    # A range deep into a file far past one 512 KiB pump turn.
    with s.connect() as client:
        first=200_000_003
        client.sendall(request('/file-big',headers=[('Range',f'bytes={first}-{first+70000}')]));responses,_=read_responses(client,1)
        status,fields,body=responses[0];big=Path(s.env['FREAK_HTTP_TEST_BIG_FILE']).stat().st_size
        assert status==206 and fields[b'content-range']==f'bytes {first}-{first+70000}/{big}'.encode() and body==b'\0'*70001,(status,fields,len(body))
        s.cases+=1

def keepalive_corpus(s:Server):
    s.checkpoint('keepalive-corpus','peer-address')
    # The request reports the TCP peer: the client's own address and port,
    # the same for every request on one persistent connection.
    with s.connect() as client:
        ip,port=client.getsockname()[:2]
        for _ in range(2):
            client.sendall(request('/peer'));responses,_=read_responses(client,1)
            assert responses[0][2]==f'{ip} {port}'.encode(),(responses[0][2],ip,port)
    s.cases+=2
    s.checkpoint('keepalive-corpus','persistent-connection')
    # Five requests share one connection; the fifth announces the close.
    c=http.client.HTTPConnection('127.0.0.1',s.port,timeout=4);sockets=set()
    for i in range(5):
        c.request('GET','/hello/n'+str(i));sockets.add(id(c.sock));r=c.getresponse();assert r.status==200 and r.read()==('n'+str(i)).encode()
        assert r.getheader('Connection')==('close' if i==4 else 'keep-alive'),(i,r.getheaders())
    assert len(sockets)==1,sockets;c.close();s.cases+=1
    s.checkpoint('keepalive-corpus','pipelining-and-close')
    with s.connect() as client:
        client.sendall(request('/hello/a')+request('/echo','POST',b'b\0b')+request('/hello/c',headers=[('Connection','close')]))
        responses,rest=read_responses(client,3)
        assert [r[2] for r in responses]==[b'a',b'b\0b',b'c'],responses
        assert [r[1][b'connection'] for r in responses]==[b'keep-alive',b'keep-alive',b'close'],responses
        assert rest==b'' and client.recv(1)==b'';s.cases+=1
    s.checkpoint('keepalive-corpus','request-cap-with-unread-pipeline')
    # The cap ends the connection with requests (and junk) still unread: the
    # last response must arrive and the stream end in FIN, not a reset.
    with s.connect() as client:
        client.sendall(b''.join(request('/hello/p'+str(i)) for i in range(7))+b'X'*49152)
        responses,rest=read_responses(client,5)
        assert [r[2] for r in responses]==[b'p0',b'p1',b'p2',b'p3',b'p4'],responses
        assert responses[-1][1][b'connection']==b'close',responses
        assert rest==b'' and client.recv(1)==b'';s.cases+=1
    s.checkpoint('keepalive-corpus','file-streaming')
    expected=Path(s.env['FREAK_HTTP_TEST_FILE']).read_bytes()
    with s.connect() as client:
        client.sendall(request('/file')+request('/file-missing')+request('/file-dir')+request('/health'))
        responses,rest=read_responses(client,4)
        assert responses[0][0]==200 and responses[0][1][b'content-type']==b'application/zip' and responses[0][1][b'connection']==b'keep-alive'
        assert hashlib.sha256(responses[0][2]).digest()==hashlib.sha256(expected).digest(),len(responses[0][2])
        assert [(r[0],r[2]) for r in responses[1:]]==[(404,b'no file'),(404,b'no file'),(200,b'healthy')],responses[1:]
        assert rest==b'';s.cases+=1
    # A client that aborts a download mid-file must not take the worker down
    # (sendfile has no MSG_NOSIGNAL).
    for linger in (False,True):
        client=s.connect();client.sendall(request('/file'));got=b''
        while len(got)<65536:
            chunk=client.recv(65536);assert chunk,got;got+=chunk
        if linger:client.setsockopt(socket.SOL_SOCKET,socket.SO_LINGER,struct.pack('ii',1,0))
        client.close();time.sleep(.2)
        assert_response(s.exchange(request('/health',headers=[('Connection','close')])),200,b'healthy');s.cases+=1
    # A reader fast enough that the socket never pushes back must still share
    # the worker: other requests are answered while the download runs.
    big=Path(s.env['FREAK_HTTP_TEST_BIG_FILE']).stat().st_size
    reader=s.connect();reader.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,4<<20)
    progress={'bytes':0,'done':None,'error':None}
    def drain():
        try:
            reader.sendall(request('/file-big',headers=[('Connection','close')]))
            while chunk:=reader.recv(1<<20):progress['bytes']+=len(chunk)
            progress['done']=time.monotonic()
        except OSError as error:progress['error']=error
    thread=threading.Thread(target=drain,daemon=True);thread.start()
    try:
        while progress['bytes']<(1<<20) and progress['done'] is None and progress['error'] is None:time.sleep(.001)
        answered=0
        while progress['done'] is None and progress['error'] is None and answered<20:
            assert_response(s.exchange(request('/health',headers=[('Connection','close')])),200,b'healthy');answered+=1
        thread.join(30);assert not thread.is_alive() and progress['error'] is None,progress
        # Headers plus the whole file arrived, and /health was answered at
        # least once while the download was still running.
        assert progress['bytes']>big and answered>=1,(progress,answered,big)
    finally:
        reader.close()
    s.cases+=2
    with s.connect() as client:
        # HEAD announces the length and sends no body: the next response follows at once.
        client.sendall(request('/file',method='HEAD')+request('/health'));raw=b''
        while raw.count(b'\r\n\r\n')<2 or not raw.endswith(b'healthy'):
            chunk=client.recv(65536);assert chunk,raw;raw+=chunk
        head,second=raw.split(b'\r\n\r\n',1)
        assert b'Content-Length: '+str(len(expected)).encode() in head and second.startswith(b'HTTP/1.1 200'),raw[:400];s.cases+=1
    s.checkpoint('keepalive-corpus','file-ranges-and-validators')
    file_ranges_and_validators(s,expected)
    s.checkpoint('keepalive-corpus','http10')
    with s.connect() as client:
        client.sendall(request('/health',version='HTTP/1.0').replace(b'Host: localhost\r\n',b''))
        responses,_=read_responses(client,1);assert responses[0][1][b'connection']==b'close' and client.recv(1)==b'';s.cases+=1
    with s.connect() as client:
        wire=request('/health',version='HTTP/1.0',headers=[('Connection','keep-alive')])
        client.sendall(wire);responses,_=read_responses(client,1);assert responses[0][1][b'connection']==b'keep-alive',responses
        client.sendall(wire);responses,_=read_responses(client,1);assert responses[0][2]==b'healthy';s.cases+=1
    s.checkpoint('keepalive-corpus','idle-close')
    with s.connect() as client:
        client.sendall(request('/health'));read_responses(client,1)
        started=time.monotonic();assert client.recv(1)==b'';idle=time.monotonic()-started
        assert .25<idle<2.5,idle;s.cases+=1
    s.checkpoint('keepalive-corpus','stalled-clients-do-not-block')
    stalled=[s.connect() for _ in range(16)];idle=[s.connect() for _ in range(16)]
    try:
        for client in stalled:client.sendall(b'GET /health HTTP/1.1\r\nHo')
        started=time.monotonic()
        for i in range(60):
            begin=time.monotonic();assert_response(s.exchange(request('/hello/x'+str(i),headers=[('Connection','close')])),200,('x'+str(i)).encode())
            assert time.monotonic()-begin<.5
        assert time.monotonic()-started<5
        # Each stalled request still meets its own header deadline.
        stalled[0].settimeout(5);out=b''
        while chunk:=stalled[0].recv(4096):out+=chunk
        assert_rejection(parse_response(out),408)
    finally:
        for client in stalled+idle:client.close()
    s.checkpoint('keepalive-corpus','slow-reader-does-not-block')
    slow=s.connect()
    try:
        slow.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,4096);slow.sendall(request('/large',headers=[('Connection','close')]))
        time.sleep(.05)
        for i in range(30):
            begin=time.monotonic();assert_response(s.exchange(request('/health',headers=[('Connection','close')])),200,b'healthy');assert time.monotonic()-begin<.5
        out=b''
        while chunk:=slow.recv(65536):out+=chunk
        assert_response(parse_response(out),200,bytes((i*17+3)&255 for i in range(262144)))
    finally:
        slow.close()
    s.cases+=31
    s.checkpoint('keepalive-corpus','pipelining-does-not-starve-others')
    # Five pipelined 150 ms requests on one connection must not hold a second
    # client until the whole pipeline drains: it is served after at most one
    # more pipelined turn.
    with s.connect() as piped:
        piped.sendall(b''.join(request('/slow') for _ in range(5)));time.sleep(.02)
        begin=time.monotonic();assert_response(s.exchange(request('/health',headers=[('Connection','close')])),200,b'healthy')
        waited=time.monotonic()-begin;assert waited<.6,waited
        responses,_=read_responses(piped,5);assert [r[2] for r in responses]==[b'slow']*5,responses
    s.cases+=6
    s.checkpoint('keepalive-corpus','undispatched-body-is-retained')
    # A body still being received has no request ticket yet but must count.
    baseline=int(s.exchange(request('/retained',headers=[('Connection','close')]))[2])
    with s.connect() as upload:
        upload.sendall(request('/echo','POST',b'',headers=[('Content-Length','200000')])+b'u'*100000);time.sleep(.2)
        grown=int(s.exchange(request('/retained',headers=[('Connection','close')]))[2])
        assert grown-baseline>=100000,(baseline,grown)
    s.cases+=2
    s.checkpoint('keepalive-corpus','rejection-flood-is-bounded')
    # 200 truncated uploads arrive while the application is busy: their
    # queued rejections count against the 64-connection cap, so admission
    # pauses instead of queueing every one of them (the harness checks the
    # queue length on every dispatch).
    busy=s.connect()
    try:
        busy.sendall(request('/slow',headers=[('Connection','close')]));time.sleep(.03)
        flood=[socket.create_connection(('127.0.0.1',s.port),timeout=10) for _ in range(200)]
        for client in flood:client.sendall(request('/echo','POST',b'',headers=[('Content-Length','1000')])+b'truncated')
        for client in flood:client.close()
        out=b''
        while chunk:=busy.recv(4096):out+=chunk
        assert_response(parse_response(out),200,b'slow')
    finally:
        busy.close()
    for _ in range(3):assert_response(s.exchange(request('/health',headers=[('Connection','close')])),200,b'healthy')
    s.cases+=204
    s.checkpoint('keepalive-corpus','connection-burst-over-cap')
    # 200 simultaneous connections against a 64-connection cap: the backlog
    # holds the rest and every client is answered. Each client sends its
    # request as soon as it connects: an admitted connection that stays
    # silent past the idle window is closed by design, and opening all 200
    # first can take longer than that on a slow runner.
    clients=[]
    try:
        for i in range(200):
            client=socket.create_connection(('127.0.0.1',s.port),timeout=10);clients.append(client)
            client.sendall(request('/hello/c'+str(i),headers=[('Connection','close')]))
        for i,client in enumerate(clients):
            out=b''
            try:
                while chunk:=client.recv(4096):out+=chunk
            except OSError as error:
                raise AssertionError(f'burst client {i} of {len(clients)} lost its connection after {len(out)} bytes: {error!r}') from error
            assert_response(parse_response(out),200,('c'+str(i)).encode())
    finally:
        for client in clients:client.close()
    s.cases+=200

def http_get(port:int,path:str):
    with socket.create_connection(('127.0.0.1',port),timeout=4) as client:
        client.settimeout(4);client.sendall(request(path,headers=[('Connection','close')]));out=b''
        while chunk:=client.recv(4096):out+=chunk
    return parse_response(out)

def workers_corpus(exe:Path,env,progress:HttpProgress|None=None):
    s=Server(exe,'workers',env,progress)
    try:
        s.checkpoint('workers','fan-out')
        # Which idle worker wins an accept is up to the kernel: kqueue on
        # macOS can keep handing sequential connections to the same two. A
        # held worker cannot accept, so concurrent held requests reach all.
        seen={};lock=threading.Lock();deadline=time.monotonic()+30;failures=[]
        def fan_out():
            try:
                while time.monotonic()<deadline:
                    with lock:
                        if len(seen)==3:return
                    status,_,body=http_get(s.port,'/worker-hold');assert status==200,body
                    index,pid=map(int,body.split())
                    with lock:seen.setdefault(index,pid)
            except Exception as error:failures.append(error)
        threads=[threading.Thread(target=fan_out,daemon=True) for _ in range(6)]
        for thread in threads:thread.start()
        for thread in threads:thread.join(35)
        assert not failures,failures
        # Every worker is known first, so a "new" pid can only be a respawn.
        assert len(seen)==3,seen
        s.checkpoint('workers','respawn')
        victim=None
        for _ in range(3000):
            status,_,body=http_get(s.port,'/crash')
            if body.startswith(b'bye '):victim=int(body.split()[1]);break
        assert victim in seen and victim,(victim,seen)
        replaced=False;deadline=time.monotonic()+10;fresh={}
        while time.monotonic()<deadline and not replaced:
            status,_,body=http_get(s.port,'/worker');index,pid=map(int,body.split())
            if index==victim and pid!=seen[victim]:replaced=True
            fresh[index]=pid
        assert replaced,(seen,fresh)
        s.checkpoint('workers','stop-all')
        # /stop must reach the first process, and kqueue can hand every
        # sequential connection to the two children. Children hold /stop like
        # /worker-hold, so concurrent requests reach the first process too.
        stopped=threading.Event();deadline=time.monotonic()+30;errors=[]
        def stop_first():
            while not stopped.is_set() and time.monotonic()<deadline:
                try:
                    if http_get(s.port,'/stop')[2]==b'stopped':stopped.set()
                except Exception as error:
                    # Once the first process closes, the others' requests fail.
                    errors.append(error)
                    time.sleep(.02)
        threads=[threading.Thread(target=stop_first,daemon=True) for _ in range(6)]
        for thread in threads:thread.start()
        for thread in threads:thread.join(35)
        assert stopped.is_set(),('the first process never answered /stop',errors[-3:])
        try:out,err=s.process.communicate(timeout=10)
        except subprocess.TimeoutExpired as error:
            # Name what is still holding the server's pipes (#336).
            listing=b''
            if os.name!='nt':
                try:listing=subprocess.run(['ps','-ax','-o','pid,ppid,stat,command'],capture_output=True,timeout=10).stdout
                except Exception as ps_error:listing=repr(ps_error).encode()
            survivors=[line for line in listing.decode(errors='replace').splitlines() if str(exe) in line]
            raise AssertionError(('the first process answered /stop but did not exit',s.process.pid,survivors)) from error
        assert s.process.returncode==0 and not err and out.startswith(b'REPORT '),(s.process.returncode,out,err)
        # No worker may outlive the first process: the port must be closed.
        deadline=time.monotonic()+3
        while True:
            try:socket.create_connection(('127.0.0.1',s.port),timeout=1).close()
            except OSError:break
            assert time.monotonic()<deadline,'a worker outlived close'
            time.sleep(.05)
        return {'workers_seen':len(seen),'respawned':replaced}
    finally:
        s.abort()

def exercise(exe:Path,env,soak:int,progress:HttpProgress|None=None):
    if progress is not None:progress.stage('native-control','bind-stop-ownership')
    c=run([str(exe),'bind'],env=env);assert c.returncode==0 and not c.stdout and not c.stderr,(c.returncode,c.stdout,c.stderr)
    for mode,message in [('stale',b'stale server'),('double',b'stale server'),('foreign',b'stale server'),('wrong-domain',b'stale request'),('stale-request',b'stale request'),('double-request',b'stale request'),('invalid-limits',b'invalid HTTP size'),('live-audit',b'live HTTP server')]:
        if progress is not None:progress.stage('native-control',mode)
        c=run([str(exe),mode],env=env);assert c.returncode!=0 and not c.stdout and message in c.stderr,(mode,c.returncode,c.stdout,c.stderr)
    report={}
    for profile in ('normal','tight','keepalive'):
        s=Server(exe,profile,env,progress)
        try:
            if profile=='normal':normal_corpus(s,soak);invalid_corpus(s)
            elif profile=='keepalive':keepalive_corpus(s)
            else:tight_corpus(s)
            s.checkpoint('server-stop',profile)
            counts=s.stop();report[profile]={'requests':counts[0],'partial_sends':counts[1],'send_failures':counts[2],'retained_bytes':counts[3],'kernel_fds':counts[4],'oracle_cases':s.cases,
                'shared_pool_checks_after_warmup':counts[5],'shared_pool_retained_bytes':counts[6],
                'byte_buffer_capacity':counts[7],'byte_buffer_slots':counts[8],'json_document_capacity':counts[9],
                'json_document_slots':counts[10],'llvm_word_buckets':counts[11]}
            if profile=='normal' and soak>=512:assert counts[5]>0,counts
            # Partial kernel sends must occur; send failures are no longer
            # visible to the handler once a response is queued.
            if profile=='normal' and os.sys.platform.startswith('linux'):assert counts[1]>0,counts
        except BaseException:
            try:
                _,stderr=s.abort()
                if stderr:print(f'HTTP {exe.name} {profile} server stderr tail: {stderr[-2000:]!r}',flush=True)
            except Exception as cleanup_error:
                print(f'HTTP harness cleanup failed: {cleanup_error!r}',flush=True)
            raise
        else:
            s.abort()
    report['workers']=workers_corpus(exe,env,progress)
    return report

def runtime_inputs(runtime_root:Path|None):
    root=(runtime_root or Path(__file__).resolve().parents[1]).resolve(strict=True)
    if runtime_root is None or (root/'freakc/runtime').is_dir():
        runtime=root/'freakc/runtime'
        embedded=runtime/'third_party/llhttp'
        # Match the production include priority, including dual-layout roots.
        # An incomplete embedded payload must not silently borrow a parser.
        vendor=embedded if embedded.exists() else root/'third_party/llhttp'
    else:
        runtime=root;vendor=runtime/'third_party/llhttp'
    for source in (runtime/'freak_runtime.c',runtime/'freak_llvm_runtime.c',runtime/'freak_v35_http.inc',vendor/'freak_amalgamation.inc'):
        if not source.is_file():raise FileNotFoundError(f'HTTP gate runtime input is missing: {source}')
    return runtime,vendor

def main():
    p=argparse.ArgumentParser();p.add_argument('--clang',default=os.environ.get('FREAK_CLANG','clang'));p.add_argument('--runtime-root',type=Path);p.add_argument('--optimization',type=int,choices=(0,2,3),action='append');p.add_argument('--adapter',choices=('c','llvm'),action='append');p.add_argument('--sanitize',action='store_true');p.add_argument('--soak',type=int,default=1000);p.add_argument('--report',type=Path);args=p.parse_args()
    report={'matrices':[]}
    with HttpProgress(args.report,report,len(args.optimization or (0,2,3))*len(args.adapter or ('c','llvm'))) as progress:
        progress.stage('input-provenance')
        assert args.soak>=0
        clang=shutil.which(args.clang);assert clang,args.clang
        runtime,vendor=runtime_inputs(args.runtime_root)
        pinned_paths=sorted(p for p in runtime.iterdir() if p.suffix in ('.c','.h','.inc'))
        pinned_paths+=sorted(p for p in vendor.rglob('*') if p.is_file())
        pinned={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in pinned_paths}
        env=os.environ.copy();env['ASAN_OPTIONS']='detect_leaks=1:halt_on_error=1';env['UBSAN_OPTIONS']='halt_on_error=1'
        report.update({'runtime_sha256':hashlib.sha256((runtime/'freak_runtime.c').read_bytes()).hexdigest(),'http_sha256':hashlib.sha256((runtime/'freak_v35_http.inc').read_bytes()).hexdigest(),'pinned_input_sha256':pinned,'clang':str(Path(clang).resolve()),'clang_sha256':hashlib.sha256(Path(clang).read_bytes()).hexdigest(),'clang_version':run([clang,'--version']).stdout.decode().splitlines()[0],'sanitize':args.sanitize,'matrices':[]})
        progress.stage('input-provenance-complete')
        with tempfile.TemporaryDirectory(prefix='freak-http-floor-') as temporary:
            root=Path(temporary);h=root/'http.c';h.write_text(HARNESS)
            # Eight MiB and change: far past the 1 MiB buffered-body cap.
            stream=root/'stream.bin';stream.write_bytes(hashlib.sha256(b'freak').digest()*(262144)+b'tail'*31);env['FREAK_HTTP_TEST_FILE']=str(stream)
            big=root/'big.bin'
            with big.open('wb') as handle:handle.truncate(256<<20)
            env['FREAK_HTTP_TEST_BIG_FILE']=str(big)
            small=root/'small.bin';small.write_bytes(b'AAAA');env['FREAK_HTTP_TEST_SMALL_FILE']=str(small)
            flags=['-lws2_32','-lshell32'] if os.name=='nt' else ['-lm','-pthread']
            if os.sys.platform.startswith('linux'):flags+=['-Wl,--wrap=send']
            if args.sanitize:
                progress.stage('sanitizer-control','compile')
                flags+=['-fsanitize=address,undefined,function','-fno-omit-frame-pointer','-g']
                control=root/'control.c';control.write_text('#include <stdlib.h>\nint main(int n,char **v){volatile char *p=malloc(1);p[n+4]=3;free((void*)p);return 0;}\n')
                exe=root/'control';c=run([clang,str(control),'-O0',*flags,'-o',str(exe)]);assert c.returncode==0,c.stderr.decode()
                progress.stage('sanitizer-control','execute')
                c=run([str(exe)],env=env);assert c.returncode!=0 and b'AddressSanitizer' in c.stderr,c.stderr.decode();report['sanitizer_failing_control']=True
            for opt in args.optimization or (0,2,3):
                for adapter in args.adapter or ('c','llvm'):
                    progress.matrix_started('adapter',adapter,opt)
                    progress.stage('matrix-compile','raw-harness')
                    exe=root/f'http-{adapter}-O{opt}'
                    command=[clang,str(h),str(runtime/'freak_llvm_runtime.c'),f'-I{runtime}',f'-O{opt}','-DFREAK_RUNTIME_OWNERSHIP_AUDIT=1','-DFREAK_C_RUNTIME_OWNERSHIP_AUDIT=1',*flags,'-o',str(exe)]
                    if adapter=='llvm':command.insert(1,'-DUSE_LLVM_ADAPTER=1')
                    c=run(command);assert c.returncode==0,c.stderr.decode()
                    corpus=exercise(exe,env,args.soak,progress);report['matrices'].append({'adapter':adapter,'optimization':opt,'corpus':corpus,'bind_stop_ownership':True,'controlled_errors':8})
                    progress.matrix_finished()
                    print(f'PASS HTTP {adapter} O{opt}: {corpus}',flush=True)
        progress.stage('final-input-verification')
        assert pinned=={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in pinned_paths},'runtime inputs changed during verification'
        report['pinned_inputs_unchanged']=True
        progress.passed()
if __name__=='__main__':main()
