#ifndef FREAK_V35_HTTP_INCLUDED
#define FREAK_V35_HTTP_INCLUDED 1
/* Bounded HTTP/1 request transport with a per-process event loop. Routing
   belongs to the application, which still sees one request at a time through
   next_request. Behind it the runtime accepts, reads, parses and writes every
   connection concurrently (epoll on Linux, kqueue on macOS/BSD, WSAPoll on
   Windows), keeps HTTP/1.1 connections alive, and can fan one listener out to
   worker processes for multi-core throughput. Included after the shared
   ByteBuffer/socket/word substrate. */
#if __has_include("third_party/llhttp/freak_amalgamation.inc")
#include "third_party/llhttp/freak_amalgamation.inc"
#else
#include "../../third_party/llhttp/freak_amalgamation.inc"
#endif
#ifndef _WIN32
#include <arpa/inet.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <sys/resource.h>
#if defined(__linux__)
#include <sys/epoll.h>
#include <sys/prctl.h>
#include <sys/sendfile.h>
#define FREAK_HTTP_EPOLL 1
/* accept4 is declared only under _GNU_SOURCE; the symbol is in every libc. */
extern int accept4(int,struct sockaddr *,socklen_t *,int);
#elif defined(__APPLE__) || defined(__FreeBSD__) || defined(__OpenBSD__) || defined(__NetBSD__) || defined(__DragonFly__)
#include <sys/event.h>
#define FREAK_HTTP_KQUEUE 1
#if defined(__APPLE__) && !defined(FREAK_HTTP_NO_SENDFILE)
#include <sys/uio.h>
#define FREAK_HTTP_BSD_SENDFILE 1
/* <sys/socket.h> hides sendfile when an earlier include fixed strict POSIX
   without _DARWIN_C_SOURCE; the symbol is always in libSystem. */
struct sf_hdtr;
extern int sendfile(int,int,off_t,off_t *,struct sf_hdtr *,int);
#endif
#else
#define FREAK_HTTP_POLL 1
#endif
#else
#define FREAK_HTTP_WSAPOLL 1
#endif

#define FREAK_HTTP_SERVER_DOMAIN UINT64_C(0x9000000000000000)
#define FREAK_HTTP_REQUEST_DOMAIN UINT64_C(0xb000000000000000)
#define FREAK_HTTP_DOMAIN_MASK UINT64_C(0xf000000000000000)
#define FREAK_HTTP_GENERATION_MAX UINT32_C(0x0fffffff)
#define FREAK_HTTP_MAX_WORKERS 256
#define FREAK_HTTP_EVENTS 256
#define FREAK_HTTP_SWEEP_MS 10
/* Up-front reservation for a Content-Length body: covers ordinary API and
   form bodies in one allocation while capping what a silent client pins. */
#define FREAK_HTTP_BODY_PRERESERVE (64u*1024u)
#define FREAK_HTTP_INLINE_HEADERS 8
#define FREAK_HTTP_DISPATCH_CREDIT 32
/* Pipelined requests of one connection dispatched back to back before the
   next one queues behind the other connections again. */
#define FREAK_HTTP_PIPELINE_RUN 32
#if defined(__SSE2__) && (defined(__GNUC__) || defined(__clang__))
#include <emmintrin.h>
#define FREAK_HTTP_SSE2 1
#endif
#define FREAK_HTTP_INLINE_ARENA 384
#ifdef _WIN32
#define FREAK_HTTP_POLL_IN POLLRDNORM
#define FREAK_HTTP_POLL_OUT POLLWRNORM
#else
#define FREAK_HTTP_POLL_IN POLLIN
#define FREAK_HTTP_POLL_OUT POLLOUT
#endif
enum { FREAK_HTTP_CONN_READ=1, FREAK_HTTP_CONN_QUEUED, FREAK_HTTP_CONN_APP, FREAK_HTTP_CONN_WRITE, FREAK_HTTP_CONN_DRAIN };
typedef struct { size_t line,headers,count,body,chunk_metadata,trailers; uint64_t header_ms,body_ms,idle_ms; } freak_http_limits;
/* A parsed field: a span in its request's arena (method, target, header
   names and values, response headers), never an allocation of its own. */
typedef struct { unsigned char *data; size_t length; } freak_http_text;
typedef struct { freak_http_text name,value; bool trailer; } freak_http_header;
typedef struct freak_http_conn freak_http_conn;
typedef struct freak_http_request freak_http_request;
typedef struct freak_http_server {
    uint32_t generation;
    bool in_use,started,spawned,workers_set;
    atomic_bool stopping;
    freak_native_socket listener;
    int status,port,family,requested_port;
    int64_t active,ticket;
    int last_ready; /* events the last epoll_wait returned (oni mode re-polls a full batch) */
    /* Oni slots parked in next_request on this server. Several oni may
       accept at once; each queued request wakes one of them. */
    int64_t *parked; size_t parked_count,parked_capacity;
    /* Requests next_request may still hand out before it polls again, so
       queued work cannot keep other connections waiting for long. */
    int dispatch_credit;
    uint64_t polled_ms; /* coarse time of the last poll (blocking-caller dispatch credit) */
    /* oni::poll count when the poller was last read to empty: while it is
       unchanged no readiness can be waiting unseen (oni mode). */
    uint64_t drained_epoch; bool drained;
    freak_http_limits limits;
    uint64_t keep_alive_ms; size_t keep_alive_requests,max_connections;
    /* Queued requests whose connection is gone (rejections, closed peers):
       they still hold memory, so they count against max_connections. */
    size_t detached_queued;
    int workers,worker_index;
    /* Event loop. */
#if defined(FREAK_HTTP_EPOLL) || defined(FREAK_HTTP_KQUEUE)
    int poller;
#endif
    bool listener_armed;
    /* next_sweep: the earliest deadline any connection may have reached;
       every place that sets an earlier one lowers it (freak_http_due). */
    uint64_t accept_pause_until,next_sweep,last_sweep;
    freak_http_conn **conns; size_t conn_count,conn_capacity;
    freak_http_conn *graveyard,*hot;
    /* Connections holding back the output of pipelined responses. */
    freak_http_conn *held;
    uint64_t held_since_ms; /* coarse time the held list last became non-empty */
    freak_http_request *ready_head,*ready_tail;
    /* Worker supervision. */
#ifdef _WIN32
    HANDLE job,parent_process;
    /* Workers share one listener. Winsock's accept() on it can block even
       in non-blocking mode when another process takes the pending
       connection first, so workers accept one at a time under this mutex. */
    HANDLE accept_lock;
    HANDLE children[FREAK_HTTP_MAX_WORKERS];
#else
    pid_t children[FREAK_HTTP_MAX_WORKERS];
    pid_t parent_pid;
#endif
    uint64_t respawn_after[FREAK_HTTP_MAX_WORKERS];
    char address[128];
    char error[192];
} freak_http_server;
struct freak_http_request {
    uint32_t slot;
    bool headers_done,message_done,line_done,chunk_line,expect_continue,responded,head_method,started,persistent;
    /* Queued complete, then its client left: skipped at dispatch, never handed out. */
    bool abandoned;
    /* Buffered behind a held response: runs next, ahead of other connections. */
    bool pipelined;
    freak_native_socket socket;
    int status,response_status;
    int64_t server,body;
    freak_http_limits limits;
    uint64_t header_deadline,body_deadline,idle_deadline;
    size_t line_wire,header_wire,raw_wire,chunk_wire,trailer_wire;
    freak_http_text method,target;
    freak_http_header *headers,*response_headers;
    size_t header_count,header_capacity,response_count,response_capacity,response_wire;
    int current_header;
    llhttp_t parser;
    freak_http_conn *conn;
    freak_http_request *ready_next;
    /* Every field's bytes, back to back. A typical request and its response
       headers fit the inline space; a bigger one moves to one heap block. */
    unsigned char *arena; size_t arena_length,arena_capacity;
    char error[192];
    /* The TCP peer of the connection the request arrived on. */
    char peer_ip[48]; int peer_port;
    freak_http_header header_inline[FREAK_HTTP_INLINE_HEADERS],response_inline[FREAK_HTTP_INLINE_HEADERS];
    unsigned char arena_inline[FREAK_HTTP_INLINE_ARENA];
};
struct freak_http_conn {
    freak_native_socket socket;
    freak_http_server *server;
    size_t index,served,drained;
    int state;
    bool readable,writable,close_after_write,drain_after_write,dead,hot;
    /* held: queued responses wait for the ones behind them in the input,
       to leave in one write. listed: on the server's held list. */
    bool held,listed;
    /* peer_closed: an event reported a hangup; reads then go to EOF. */
    bool peer_closed;
    /* run: pipelined requests queued at the front in a row. host: the last
       Host value this connection sent that passed validation. */
    uint8_t run,host_length;
    unsigned char host[62];
    /* Last poll before the current run of pipelined requests began. */
    uint64_t run_ms;
    freak_http_request *request;
    freak_http_conn *grave_next,*hot_next,*held_next;
    unsigned char *in,*out; size_t in_length,in_offset,out_length,out_offset;
    /* A streamed file response: -1 when none. */
    int file; uint64_t file_offset,file_remaining;
    uint64_t accepted_at,idle_deadline,write_deadline,write_idle,drain_deadline;
    char peer_ip[48]; int peer_port;
};
typedef struct { uint32_t generation; freak_http_request *request; } freak_http_ticket;
typedef union { max_align_t alignment; struct { size_t size; } metadata; } freak_http_allocation;
static size_t freak_http_owned_bytes, freak_http_server_live, freak_http_request_live, freak_http_socket_live, freak_http_connection_live;
static freak_http_server **freak_http_servers;
static freak_http_ticket *freak_http_requests;
static size_t freak_http_server_slots,freak_http_server_capacity,freak_http_request_slots,freak_http_request_capacity;
/* No request ticket slot below this one is free: the scan for a free slot
   starts here instead of at 0. */
static size_t freak_http_request_free_hint;
static bool freak_http_cleanup_registered,freak_http_settings_ready;
static llhttp_settings_t freak_http_settings;
static unsigned char freak_http_scratch[65536];
/* One output buffer the process lends to a connection with nothing queued
   while it formats and sends a response; only bytes the socket did not
   take move to the connection's own queue. Thousands of keep-alive
   connections then hold no output buffer each. */
static unsigned char *freak_http_shared_out;

static void freak_http_poll_hook(void); static bool freak_http_flush(freak_http_conn *conn);
static _Noreturn void freak_http_fail(const char *message) { fprintf(stderr,"FREAK: HTTP floor: %s\n",message); exit(1); }
/* Request deadlines are tens of milliseconds and up, so the kernel's tick
   clock is precise enough and costs no clocksource read per request. */
static uint64_t freak_http_now_ms(void) {
#if defined(__linux__) && defined(CLOCK_MONOTONIC_COARSE)
    struct timespec ts;
    if(clock_gettime(CLOCK_MONOTONIC_COARSE,&ts)==0) return (uint64_t)ts.tv_sec*1000+(uint64_t)ts.tv_nsec/1000000;
#endif
    return freak_command_now_ms();
}
static void *freak_http_allocate(size_t size) {
    if(size>SIZE_MAX-sizeof(freak_http_allocation) || size>SIZE_MAX-freak_http_owned_bytes) freak_http_fail("allocation overflow");
    freak_http_allocation *block=calloc(1,sizeof(*block)+(size?size:1));
    if(!block) freak_http_fail("out of memory");
    block->metadata.size=size; freak_http_owned_bytes+=size; return block+1;
}
/* Like freak_http_allocate, but only the first zeroed bytes are cleared. */
static void *freak_http_allocate_prefix(size_t size,size_t zeroed) {
    if(size>SIZE_MAX-sizeof(freak_http_allocation) || size>SIZE_MAX-freak_http_owned_bytes) freak_http_fail("allocation overflow");
    freak_http_allocation *block=malloc(sizeof(*block)+(size?size:1));
    if(!block) freak_http_fail("out of memory");
    memset(block,0,sizeof(*block)+(zeroed<size?zeroed:size));
    block->metadata.size=size; freak_http_owned_bytes+=size; return block+1;
}
static void freak_http_free(void *pointer) {
    if(!pointer) return;
    freak_http_allocation *block=(freak_http_allocation *)pointer-1;
    freak_http_owned_bytes-=block->metadata.size; free(block);
}
static size_t freak_http_size(const void *pointer) { return pointer?((const freak_http_allocation *)pointer-1)->metadata.size:0; }
static void *freak_http_grow(void *pointer,size_t size) {
    void *grown=freak_http_allocate(size);
    if(pointer) { size_t old=freak_http_size(pointer); memcpy(grown,pointer,old<size?old:size); freak_http_free(pointer); }
    return grown;
}
static void freak_http_close_socket(freak_native_socket *socket) {
    if(*socket!=FREAK_INVALID_NATIVE_SOCKET) { freak_tcp_socket_native_close(*socket); *socket=FREAK_INVALID_NATIVE_SOCKET; freak_http_socket_live--; }
}
static bool freak_http_nonblocking(freak_native_socket socket) {
#ifdef _WIN32
    u_long enabled=1;
    return ioctlsocket(socket,FIONBIO,&enabled)==0 && SetHandleInformation((HANDLE)socket,HANDLE_FLAG_INHERIT,0);
#else
    int flags=fcntl(socket,F_GETFL,0),fdflags=fcntl(socket,F_GETFD,0);
    return flags>=0 && fdflags>=0 && fcntl(socket,F_SETFL,flags|O_NONBLOCK)==0 && fcntl(socket,F_SETFD,fdflags|FD_CLOEXEC)==0;
#endif
}
static unsigned char freak_http_lower(unsigned char c) { return c>='A'&&c<='Z' ? (unsigned char)(c+('a'-'A')) : c; }
static inline bool freak_http_equal(const unsigned char *a,size_t length,const char *b) {
    if(strlen(b)!=length) return false;
    for(size_t i=0;i<length;i++) if(freak_http_lower(a[i])!=(unsigned char)b[i]) return false;
    return true;
}
/* A stored request header name is already lowercase: compare exactly. */
#define FREAK_HTTP_NAME_IS(text,literal) ((text)->length==sizeof(literal)-1 && memcmp((text)->data,literal,sizeof(literal)-1)==0)
/* A response field value: no control byte but HTAB, no DEL. Eight bytes
   at a time while none is below 0x20 or equal to 0x7f; any hit (a tab, say)
   is settled byte by byte. */
static bool freak_http_field_value_ok(const unsigned char *bytes,size_t length) {
    const uint64_t ones=UINT64_C(0x0101010101010101),highs=UINT64_C(0x8080808080808080);
    size_t i=0;
    for(;i+8<=length;i+=8) {
        uint64_t v; memcpy(&v,bytes+i,8);
        uint64_t below=(v-ones*0x20)&~v&highs, del=((v^(ones*0x7f))-ones)&~(v^(ones*0x7f))&highs;
        if(below|del) break;
    }
    for(;i<length;i++) { unsigned char c=bytes[i]; if((c<32 && c!='\t') || c==127) return false; }
    return true;
}
/* RFC 9110 tchar: DIGIT / ALPHA / "!#$%&'*+-.^_`|~", as a bit per ASCII code. */
static bool freak_http_token(unsigned char c) {
    static const uint64_t tchar[2]={UINT64_C(0x03ff6cfa00000000),UINT64_C(0x57ffffffc7fffffe)};
    return c<128 && ((tchar[c>>6]>>(c&63))&1)!=0;
}
static bool freak_http_hex(unsigned char c) { return (c>='0'&&c<='9')||(c>='a'&&c<='f')||(c>='A'&&c<='F'); }
static freak_http_server *freak_http_require_server(int64_t ticket) {
    uint64_t bits=(uint64_t)ticket; uint32_t slot=(uint32_t)bits,generation=(uint32_t)(bits>>32)&FREAK_HTTP_GENERATION_MAX;
    if((bits&FREAK_HTTP_DOMAIN_MASK)!=FREAK_HTTP_SERVER_DOMAIN || !slot || slot>freak_http_server_slots) freak_http_fail("invalid or stale server ticket");
    freak_http_server *server=freak_http_servers[slot-1];
    if(!server->in_use || server->generation!=generation) freak_http_fail("invalid or stale server ticket"); return server;
}
static freak_http_request *freak_http_require_request(int64_t ticket) {
    uint64_t bits=(uint64_t)ticket; uint32_t slot=(uint32_t)bits,generation=(uint32_t)(bits>>32)&FREAK_HTTP_GENERATION_MAX;
    if((bits&FREAK_HTTP_DOMAIN_MASK)!=FREAK_HTTP_REQUEST_DOMAIN || !slot || slot>freak_http_request_slots) freak_http_fail("invalid or stale request ticket");
    freak_http_ticket *entry=&freak_http_requests[slot-1];
    if(!entry->request || entry->generation!=generation) freak_http_fail("invalid or stale request ticket"); return entry->request;
}
static freak_http_server *freak_http_find_server(int64_t ticket) {
    uint64_t bits=(uint64_t)ticket; uint32_t slot=(uint32_t)bits;
    if((bits&FREAK_HTTP_DOMAIN_MASK)!=FREAK_HTTP_SERVER_DOMAIN || !slot || slot>freak_http_server_slots) return NULL;
    freak_http_server *server=freak_http_servers[slot-1];
    return server->in_use && server->generation==((bits>>32)&FREAK_HTTP_GENERATION_MAX) ? server : NULL;
}
static inline void freak_http_due(freak_http_server *server,uint64_t at) { if(at<server->next_sweep) server->next_sweep=at; }
static bool freak_http_stopping(const freak_http_server *server) { return atomic_load_explicit(&((freak_http_server *)server)->stopping,memory_order_acquire); }
static void freak_http_error(freak_http_request *request,int status,const char *message) {
    if(!request->status) {
        request->status=status; snprintf(request->error,sizeof(request->error),"%s",message);
        /* Failed requests expose status and error, not a parsed body. Drop
           partial input before queueing the rejection: the poller may admit
           the next request before the application collects this ticket. */
        if(request->body) { freak_byte_buffer_release(request->body); request->body=0; }
    }
}
static void freak_http_rebase(freak_http_text *text,const unsigned char *from,unsigned char *to) { if(text->data) text->data=to+(text->data-from); }
/* Append to a field of the request. Fields are written one after another,
   so the growing field is normally the arena's tail and the bytes land in
   place; a field that is not the tail moves there first. */
static void freak_http_field_append(freak_http_request *request,freak_http_text *text,const void *bytes,size_t length,size_t limit) {
    if(length>limit-text->length) freak_http_fail("internal bounded text admission failed");
    bool at_tail=text->data && text->data+text->length==request->arena+request->arena_length;
    size_t moving=at_tail?0:text->length;
    if(length>SIZE_MAX-moving || length+moving>SIZE_MAX-request->arena_length) freak_http_fail("allocation overflow");
    size_t required=request->arena_length+moving+length;
    if(required>request->arena_capacity) {
        size_t capacity=request->arena_capacity?request->arena_capacity:FREAK_HTTP_INLINE_ARENA;
        while(capacity<required) { if(capacity>SIZE_MAX/2) freak_http_fail("allocation overflow"); capacity*=2; }
        unsigned char *from=request->arena,*to=freak_http_allocate(capacity);
        if(request->arena_length) memcpy(to,from,request->arena_length);
        freak_http_rebase(&request->method,from,to); freak_http_rebase(&request->target,from,to);
        for(size_t i=0;i<request->header_count;i++) { freak_http_rebase(&request->headers[i].name,from,to); freak_http_rebase(&request->headers[i].value,from,to); }
        for(size_t i=0;i<request->response_count;i++) { freak_http_rebase(&request->response_headers[i].name,from,to); freak_http_rebase(&request->response_headers[i].value,from,to); }
        if(from!=request->arena_inline) freak_http_free(from);
        request->arena=to; request->arena_capacity=capacity;
    }
    unsigned char *tail=request->arena+request->arena_length;
    if(!at_tail) { if(moving) memmove(tail,text->data,moving); text->data=tail; request->arena_length+=moving; }
    if(length) memcpy(request->arena+request->arena_length,bytes,length);
    request->arena_length+=length; text->length+=length;
}
static freak_http_header *freak_http_grow_headers(freak_http_header *headers,const freak_http_header *inline_headers,size_t count,size_t capacity) {
    freak_http_header *grown=freak_http_allocate(capacity*sizeof(*grown));
    if(count) memcpy(grown,headers,count*sizeof(*grown));
    if(headers!=inline_headers) freak_http_free(headers);
    return grown;
}
static freak_word freak_http_word(const unsigned char *bytes,size_t length) {
    if(!freak_byte_buffer_utf8_valid(bytes,length)) freak_http_fail("header value is binary; use the bytes getter");
    char *copy=freak_command_allocate(length+1,1); if(length) memcpy(copy,bytes,length); return freak_word_own(copy,length);
}
/* Bytes the parser already admitted as visible ASCII (target, method). */
static freak_word freak_http_ascii_word(const unsigned char *bytes,size_t length) {
    char *copy=malloc(length+1); if(!copy) freak_http_fail("out of memory");
    if(length) memcpy(copy,bytes,length); copy[length]=0; return freak_word_own(copy,length);
}
static int64_t freak_http_bytes(const unsigned char *bytes,size_t length) {
    int64_t ticket=freak_byte_buffer_with_capacity((int64_t)length);
    freak_byte_buffer_record *buffer=freak_byte_buffer_require(ticket,"HTTP bytes getter");
    if(length) memcpy(buffer->data,bytes,length); buffer->length=length; return ticket;
}
/* Growable byte queue: the unread pipelined input or unsent output of a
   connection. Offsets keep partial progress without memmove per write. */
/* An emptied queue keeps at most 64 KiB, so one large download or upload
   does not stay resident on an idle keep-alive connection. */
static void freak_http_queue_trim(unsigned char **queue,size_t *length,size_t *offset) {
    if(*offset!=*length) return;
    *offset=*length=0;
    if(freak_http_size(*queue)>65536) { freak_http_free(*queue); *queue=NULL; }
}
/* Room for count more bytes at the queue's end; the caller writes them and
   adds count to *length. */
static unsigned char *freak_http_queue_reserve(unsigned char **queue,size_t *length,size_t *offset,size_t count) {
    if(*offset && *offset==*length) { *offset=0; *length=0; }
    size_t capacity=freak_http_size(*queue);
    if(*length+count>capacity) {
        size_t live=*length-*offset;
        if(*offset && live+count<=capacity) { memmove(*queue,*queue+*offset,live); }
        else {
            size_t next=capacity?capacity:4096; while(next<live+count) { if(next>SIZE_MAX/2) freak_http_fail("queue overflow"); next*=2; }
            unsigned char *grown=freak_http_allocate(next); if(live) memcpy(grown,*queue+*offset,live); freak_http_free(*queue); *queue=grown;
        }
        *length=live; *offset=0;
    }
    return *queue+*length;
}
static void freak_http_queue_append(unsigned char **queue,size_t *length,size_t *offset,const void *bytes,size_t count) {
    if(!count) return;
    memcpy(freak_http_queue_reserve(queue,length,offset,count),bytes,count); *length+=count;
}
/* Released request records are kept for the next keep-alive turn (capped), and
   given back when the last server closes. new_request re-zeroes the prefix, so
   a reused record starts exactly like a fresh one. */
/* Keep one spare per process: the synchronous hot path reuses its previous
   released record, while bursts cannot leave a larger high-water allocation
   behind at zero live connections. Physical retention remains counted. */
#define FREAK_HTTP_REQUEST_CACHE 1
static freak_http_request *freak_http_request_cache;
static size_t freak_http_request_cached;
static void freak_http_request_cache_drain(void) {
    while(freak_http_request_cache) { freak_http_request *r=freak_http_request_cache; freak_http_request_cache=r->ready_next; freak_http_free(r); }
    freak_http_request_cached=0;
}
static void freak_http_free_request(freak_http_request *request) {
    if(request->arena!=request->arena_inline) freak_http_free(request->arena);
    if(request->headers!=request->header_inline) freak_http_free(request->headers);
    if(request->response_headers!=request->response_inline) freak_http_free(request->response_headers);
    if(request->body) freak_byte_buffer_release(request->body);
    if(request->slot) {
        freak_http_ticket *entry=&freak_http_requests[request->slot-1]; entry->request=NULL; freak_http_request_live--;
        if(request->slot-1<freak_http_request_free_hint) freak_http_request_free_hint=request->slot-1;
    }
#ifndef FREAK_SLAB_ASAN_ACTIVE
    /* Cached records still consume memory. Keep them in retained-byte totals.
       ASan builds free released records so a stale native access is detected
       rather than masked by an unpoisoned freelist. */
    if(freak_http_server_live && freak_http_request_cached<FREAK_HTTP_REQUEST_CACHE) {
        request->ready_next=freak_http_request_cache; freak_http_request_cache=request; freak_http_request_cached++;
        return;
    }
#endif
    freak_http_free(request);
}
static int freak_http_on_method(llhttp_t *,const char *,size_t); static int freak_http_on_target(llhttp_t *,const char *,size_t);
static int freak_http_on_field(llhttp_t *,const char *,size_t); static int freak_http_on_value(llhttp_t *,const char *,size_t);
static int freak_http_on_value_complete(llhttp_t *); static int freak_http_on_headers(llhttp_t *);
static int freak_http_on_body(llhttp_t *,const char *,size_t); static int freak_http_on_chunk(llhttp_t *);
static int freak_http_on_chunk_complete(llhttp_t *); static int freak_http_on_complete(llhttp_t *);
static void freak_http_init_settings(void) {
    if(freak_http_settings_ready) return;
    llhttp_settings_t *settings=&freak_http_settings; llhttp_settings_init(settings);
    settings->on_method=freak_http_on_method; settings->on_url=freak_http_on_target;
    settings->on_header_field=freak_http_on_field; settings->on_header_value=freak_http_on_value;
    settings->on_header_value_complete=freak_http_on_value_complete; settings->on_headers_complete=freak_http_on_headers;
    settings->on_body=freak_http_on_body; settings->on_chunk_header=freak_http_on_chunk;
    settings->on_chunk_complete=freak_http_on_chunk_complete; settings->on_message_complete=freak_http_on_complete;
    freak_http_settings_ready=true;
}
static freak_http_request *freak_http_new_request(freak_http_server *server,freak_http_conn *conn) {
    /* The inline header and arena space is written before it is read. */
    freak_http_request *request=freak_http_request_cache;
    if(request) { freak_http_request_cache=request->ready_next; freak_http_request_cached--; }
    else request=freak_http_allocate_prefix(sizeof(freak_http_request),0);
    /* The slow parser is initialized by llhttp_init before any of its state
       other than the data sentinel is read. Error/peer strings are owned C
       strings, so only their initial terminator is needed for an empty value.
       All intervening request metadata still starts zeroed. */
    memset(request,0,offsetof(freak_http_request,parser));
    request->parser.data=NULL;
    memset((unsigned char *)request+offsetof(freak_http_request,conn),0,offsetof(freak_http_request,error)-offsetof(freak_http_request,conn));
    request->error[0]=0; request->peer_ip[0]=0; request->peer_port=0;
    request->socket=FREAK_INVALID_NATIVE_SOCKET; request->server=server->ticket; request->limits=server->limits;
    request->current_header=-1; request->response_status=200; request->conn=conn;
    if(conn) { memcpy(request->peer_ip,conn->peer_ip,sizeof(request->peer_ip)); request->peer_port=conn->peer_port; }
    request->arena=request->arena_inline; request->arena_capacity=FREAK_HTTP_INLINE_ARENA;
    request->headers=request->header_inline; request->header_capacity=FREAK_HTTP_INLINE_HEADERS;
    request->response_headers=request->response_inline; request->response_capacity=FREAK_HTTP_INLINE_HEADERS;
    /* The llhttp parser is set up by freak_http_feed only if it is needed. */
    return request;
}
static int64_t freak_http_ticket_for(freak_http_request *request) {
    size_t slot=freak_http_request_free_hint;
    while(slot<freak_http_request_slots && (freak_http_requests[slot].request || freak_http_requests[slot].generation==FREAK_HTTP_GENERATION_MAX)) slot++;
    freak_http_request_free_hint=slot+1;
    if(slot==freak_http_request_slots) {
        if(slot>=UINT32_MAX-1) freak_http_fail("request ticket table exhausted");
        if(slot==freak_http_request_capacity) { size_t next=freak_http_request_capacity?freak_http_request_capacity*2:16; freak_http_requests=freak_http_grow(freak_http_requests,next*sizeof(*freak_http_requests)); freak_http_request_capacity=next; }
        freak_http_request_slots++;
    }
    freak_http_ticket *entry=&freak_http_requests[slot]; entry->generation++; entry->request=request;
    request->slot=(uint32_t)(slot+1); freak_http_request_live++;
    return (int64_t)(FREAK_HTTP_REQUEST_DOMAIN|((uint64_t)entry->generation<<32)|(slot+1));
}

/* ── Poller: one abstraction over epoll, kqueue and (WSA)poll ─────────── */
static bool freak_http_poller_open(freak_http_server *server) {
#if defined(FREAK_HTTP_EPOLL)
    server->poller=epoll_create1(EPOLL_CLOEXEC); return server->poller>=0;
#elif defined(FREAK_HTTP_KQUEUE)
    server->poller=kqueue(); if(server->poller<0) return false;
    int flags=fcntl(server->poller,F_GETFD,0); if(flags>=0) fcntl(server->poller,F_SETFD,flags|FD_CLOEXEC); return true;
#else
    (void)server; return true;
#endif
}
static void freak_http_poller_close(freak_http_server *server) {
#if defined(FREAK_HTTP_EPOLL) || defined(FREAK_HTTP_KQUEUE)
    if(server->poller>=0) { close(server->poller); server->poller=-1; }
#else
    (void)server;
#endif
}
/* Closing for good in this process: an acceptor oni may have parked on the
   poller, so the oni layer forgets it (and wakes its waiters) first, or a
   later socket that reuses the descriptor would never be watched. A forked
   worker drops its inherited poller with freak_http_poller_close alone: the
   oni epoll it would touch is still shared with the parent then. */
static void freak_http_poller_retire(freak_http_server *server) {
#if defined(FREAK_HTTP_EPOLL) || defined(FREAK_HTTP_KQUEUE)
    if(server->poller>=0) freak_oni_socket_closing((uint64_t)server->poller);
#endif
    freak_http_poller_close(server);
}
/* Connections are edge-triggered for read and write once, for their whole
   life: state changes never cost a syscall. readable/writable remember an
   edge until a call reports would-block. */
static bool freak_http_poller_add(freak_http_conn *conn) {
#if defined(FREAK_HTTP_EPOLL)
    struct epoll_event event={0}; event.events=EPOLLIN|EPOLLOUT|EPOLLRDHUP|EPOLLET; event.data.ptr=conn;
    return epoll_ctl(conn->server->poller,EPOLL_CTL_ADD,conn->socket,&event)==0;
#elif defined(FREAK_HTTP_KQUEUE)
    struct kevent changes[2];
    EV_SET(&changes[0],conn->socket,EVFILT_READ,EV_ADD|EV_CLEAR,0,0,conn);
    EV_SET(&changes[1],conn->socket,EVFILT_WRITE,EV_ADD|EV_CLEAR,0,0,conn);
    return kevent(conn->server->poller,changes,2,NULL,0,NULL)==0;
#else
    (void)conn; return true;
#endif
}
static bool freak_http_listener_arm(freak_http_server *server,bool armed) {
    if(server->listener_armed==armed || server->listener==FREAK_INVALID_NATIVE_SOCKET) return true;
#if defined(FREAK_HTTP_EPOLL)
    if(armed) {
        struct epoll_event event={0}; event.events=EPOLLIN; event.data.ptr=NULL;
        /* Workers share one listener: wake one of them per connection. */
#ifdef EPOLLEXCLUSIVE
        if(server->workers>1) event.events|=EPOLLEXCLUSIVE;
#endif
        if(epoll_ctl(server->poller,EPOLL_CTL_ADD,server->listener,&event)!=0) return false;
    } else epoll_ctl(server->poller,EPOLL_CTL_DEL,server->listener,NULL);
#elif defined(FREAK_HTTP_KQUEUE)
    struct kevent change; EV_SET(&change,server->listener,EVFILT_READ,armed?EV_ADD:EV_DELETE,0,0,NULL);
    if(kevent(server->poller,&change,1,NULL,0,NULL)!=0 && armed) return false;
#endif
    server->listener_armed=armed; return true;
}

static void freak_http_close_file(freak_http_conn *conn) {
    if(conn->file<0) return;
#ifdef _WIN32
    _close(conn->file);
#else
    close(conn->file);
#endif
    conn->file=-1; conn->file_remaining=0;
}
static void freak_http_conn_destroy(freak_http_conn *conn) {
    if(conn->dead) return;
    freak_http_server *server=conn->server; conn->dead=true;
#if defined(FREAK_HTTP_EPOLL)
    if(server->poller>=0) epoll_ctl(server->poller,EPOLL_CTL_DEL,conn->socket,NULL);
#endif
    freak_http_close_socket(&conn->socket); freak_http_close_file(conn);
    if(conn->request) {
        freak_http_request *request=conn->request; conn->request=NULL; request->conn=NULL; request->socket=FREAK_INVALID_NATIVE_SOCKET;
        /* An internal parse state belongs to the connection. A queued one
           stays in the queue (it is singly linked) until dispatch reaches it.
           A failure keeps its own status and is still delivered. A complete
           request whose client left (a peer reset while earlier responses
           were still going out) is abandoned and skipped at dispatch: no one
           can read its answer, and it must not come back as a 503, which
           callers take to mean the server itself stopped. */
        if(conn->state==FREAK_HTTP_CONN_QUEUED) { if(!request->status) request->abandoned=true; server->detached_queued++; }
        else if(!request->slot) freak_http_free_request(request);
    }
    size_t last=server->conn_count-1;
    if(conn->index!=last) { server->conns[conn->index]=server->conns[last]; server->conns[conn->index]->index=conn->index; }
    server->conn_count--; freak_http_connection_live--;
    freak_http_free(conn->in); freak_http_free(conn->out); conn->in=conn->out=NULL;
    conn->grave_next=server->graveyard; server->graveyard=conn;
}
static void freak_http_bury(freak_http_server *server) {
    if(!server->graveyard) return;
    freak_http_conn **link=&server->hot;
    while(*link) { if((*link)->dead) *link=(*link)->hot_next; else link=&(*link)->hot_next; }
    link=&server->held;
    while(*link) { if((*link)->dead) *link=(*link)->held_next; else link=&(*link)->held_next; }
    while(server->graveyard) { freak_http_conn *conn=server->graveyard; server->graveyard=conn->grave_next; freak_http_free(conn); }
}
static void freak_http_park_acceptor(freak_http_server *server,int64_t slot) {
    if(server->parked_count==server->parked_capacity) { size_t next=server->parked_capacity?server->parked_capacity*2:4; server->parked=freak_http_grow(server->parked,next*sizeof(*server->parked)); server->parked_capacity=next; }
    server->parked[server->parked_count++]=slot;
}
static void freak_http_unpark_acceptor(freak_http_server *server,int64_t slot) {
    for(size_t i=0;i<server->parked_count;i++) if(server->parked[i]==slot) { server->parked[i]=server->parked[--server->parked_count]; return; }
}
/* Work queued without a socket event (a pipelined request, a finished
   write): wake one parked acceptor instead of leaving it to the next sweep
   tick. The woken one leaves the list, so the next request wakes another. */
static void freak_http_kick_acceptor(freak_http_server *server) {
    while(server->parked_count) if(freak_oni_kick(server->parked[--server->parked_count])) return;
}
static void freak_http_kick_all_acceptors(freak_http_server *server) {
    while(server->parked_count) (void)freak_oni_kick(server->parked[--server->parked_count]);
}
static void freak_http_deliver(freak_http_server *server,freak_http_request *request) {
    request->ready_next=NULL;
    if(server->ready_tail) server->ready_tail->ready_next=request; else server->ready_head=request;
    server->ready_tail=request;
    freak_http_kick_acceptor(server);
}

/* A request that was already in its connection's input when the response
   before it was held is that connection's unfinished batch: dispatching it
   next lets the whole batch leave in one write, instead of interleaving it one
   request at a time with every other busy connection. The run is bounded. */
static void freak_http_deliver_next(freak_http_server *server,freak_http_request *request) {
    request->pipelined=true;
    request->ready_next=server->ready_head; server->ready_head=request; if(!server->ready_tail) server->ready_tail=request;
    freak_http_kick_acceptor(server);
}

static void freak_http_cleanup(void) {
#if defined(FREAK_RUNTIME_OWNERSHIP_AUDIT) || defined(FREAK_C_RUNTIME_OWNERSHIP_AUDIT)
    if(freak_http_server_live || freak_http_request_live) { fprintf(stderr,"FREAK: ownership audit found live HTTP server/request owners\n"); _Exit(1); }
#endif
    for(size_t i=0;i<freak_http_server_slots;i++) {
        freak_http_server *server=freak_http_servers[i];
        if(server->in_use) {
            while(server->conn_count) freak_http_conn_destroy(server->conns[server->conn_count-1]);
            while(server->ready_head) { freak_http_request *request=server->ready_head; server->ready_head=request->ready_next; request->conn=NULL; if(!request->slot) freak_http_free_request(request); }
            freak_http_bury(server); freak_http_close_socket(&server->listener); freak_http_poller_retire(server); freak_http_free(server->conns); freak_http_free(server->parked);
        }
        freak_http_free(server);
    }
    for(size_t i=0;i<freak_http_request_slots;i++) if(freak_http_requests[i].request) { freak_http_request *request=freak_http_requests[i].request; request->conn=NULL; freak_http_free_request(request); }
    freak_http_request_cache_drain(); freak_http_free(freak_http_requests); freak_http_free(freak_http_servers); freak_http_free(freak_http_shared_out); freak_http_shared_out=NULL;
}
static void freak_http_register(void) {
    if(!freak_http_cleanup_registered) { if(atexit(freak_http_cleanup)) freak_http_fail("cannot register cleanup"); freak_http_cleanup_registered=true; }
}
static int64_t freak_http_new_server(void) {
    freak_http_register(); size_t slot=0;
    while(slot<freak_http_server_slots && (freak_http_servers[slot]->in_use || freak_http_servers[slot]->generation==FREAK_HTTP_GENERATION_MAX)) slot++;
    if(slot==freak_http_server_slots) {
        if(slot>=UINT32_MAX-1) freak_http_fail("server ticket table exhausted");
        if(slot==freak_http_server_capacity) { size_t next=freak_http_server_capacity?freak_http_server_capacity*2:16; freak_http_servers=freak_http_grow(freak_http_servers,next*sizeof(*freak_http_servers)); freak_http_server_capacity=next; }
        freak_http_servers[slot]=freak_http_allocate(sizeof(freak_http_server)); freak_http_server_slots++;
    }
    freak_http_server *server=freak_http_servers[slot]; uint32_t generation=server->generation+1; memset(server,0,sizeof(*server));
    server->generation=generation; server->in_use=true; atomic_init(&server->stopping,false); server->listener=FREAK_INVALID_NATIVE_SOCKET;
#if defined(FREAK_HTTP_EPOLL) || defined(FREAK_HTTP_KQUEUE)
    server->poller=-1;
#endif
    server->limits=(freak_http_limits){8192,32768,100,1048576,4096,8192,5000,15000,2000};
    server->keep_alive_ms=5000; server->keep_alive_requests=1000; server->max_connections=4096; server->workers=1;
    freak_http_server_live++;
    server->ticket=(int64_t)(FREAK_HTTP_SERVER_DOMAIN|((uint64_t)generation<<32)|(slot+1));
    return server->ticket;
}

/* ── Binding, including adoption of a listener a parent worker shared ─── */
#ifdef _WIN32
static bool freak_http_adopt_listener(freak_http_server *server,const char *address,int64_t port) {
    char inherited[512]; DWORD length=GetEnvironmentVariableA("FREAK_HTTP_WORKER_LISTENER",inherited,sizeof(inherited));
    if(!length || length>=sizeof(inherited)) return false;
    unsigned long long handle=0,lock=0; int requested=0,actual=0,index=0,family=0; unsigned long parent=0; char bound[128]={0};
    if(sscanf(inherited,"%llu|%llu|%d|%d|%d|%d|%lu|%127s",&handle,&lock,&requested,&actual,&family,&index,&parent,bound)!=8) return false;
    if(requested!=port || strcmp(bound,address)!=0) return false;
    SetEnvironmentVariableA("FREAK_HTTP_WORKER_LISTENER",NULL);
    server->listener=(SOCKET)handle; freak_http_socket_live++;
    if(!freak_http_nonblocking(server->listener)) return false;
    server->port=actual; server->family=family; server->worker_index=index; server->workers=1; server->workers_set=true;
    server->parent_process=OpenProcess(SYNCHRONIZE,FALSE,(DWORD)parent);
    server->accept_lock=(HANDLE)(uintptr_t)lock; SetHandleInformation(server->accept_lock,HANDLE_FLAG_INHERIT,0);
    return true;
}
#endif
int64_t freak_http_server_bind(freak_word address,int64_t port,int64_t allow_non_loopback) {
    int64_t ticket=freak_http_new_server(); freak_http_server *server=freak_http_require_server(ticket);
    if(port<0 || port>65535 || (allow_non_loopback!=0 && allow_non_loopback!=1) || !address.data || !address.length || address.length>127 || memchr(address.data,0,address.length)) goto invalid;
    char name[128]; memcpy(name,address.data,address.length); name[address.length]=0;
    struct sockaddr_storage storage; memset(&storage,0,sizeof(storage)); int family; bool loopback;
    struct sockaddr_in *v4=(struct sockaddr_in *)&storage; struct sockaddr_in6 *v6=(struct sockaddr_in6 *)&storage;
    if(inet_pton(AF_INET,name,&v4->sin_addr)==1) { family=AF_INET; v4->sin_family=AF_INET; v4->sin_port=htons((uint16_t)port); loopback=(ntohl(v4->sin_addr.s_addr)>>24)==127; }
    else if(inet_pton(AF_INET6,name,&v6->sin6_addr)==1) { family=AF_INET6; v6->sin6_family=AF_INET6; v6->sin6_port=htons((uint16_t)port); static const unsigned char local[16]={0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,1}; loopback=memcmp(&v6->sin6_addr,local,16)==0; }
    else goto invalid;
    if(!loopback && !allow_non_loopback) { snprintf(server->error,sizeof(server->error),"non-loopback bind requires explicit opt-in"); server->status=2; return ticket; }
    memcpy(server->address,name,address.length+1); server->family=family; server->requested_port=(int)port;
#ifdef _WIN32
    freak_wsa_init();
    if(freak_http_adopt_listener(server,name,port)) return ticket;
    if(server->listener!=FREAK_INVALID_NATIVE_SOCKET) goto failed;
#endif
    server->listener=socket(family,SOCK_STREAM,IPPROTO_TCP);
    if(server->listener==FREAK_INVALID_NATIVE_SOCKET) goto failed;
    freak_http_socket_live++;
    int enabled=1;
#ifdef _WIN32
    if(setsockopt(server->listener,SOL_SOCKET,SO_EXCLUSIVEADDRUSE,(const char *)&enabled,sizeof(enabled))!=0) goto failed;
#else
    if(setsockopt(server->listener,SOL_SOCKET,SO_REUSEADDR,&enabled,sizeof(enabled))!=0) goto failed;
#endif
    if(!freak_http_nonblocking(server->listener)) goto failed;
    size_t address_size=family==AF_INET?sizeof(*v4):sizeof(*v6);
    /* SOMAXCONN asks for the kernel's own ceiling (net.core.somaxconn on
       Linux); bursts queue in the kernel while the loop is busy. Winsock maps
       plain SOMAXCONN to a small provider default and resets connections that
       overflow it, so Windows asks for an explicit 65535 through the hint. */
#ifdef _WIN32
#ifndef SOMAXCONN_HINT
#define SOMAXCONN_HINT(b) (-(b))
#endif
    int backlog=SOMAXCONN_HINT(65535);
#else
    int backlog=SOMAXCONN;
#endif
    if(bind(server->listener,(struct sockaddr *)&storage,(int)address_size)!=0 || listen(server->listener,backlog)!=0) goto failed;
#ifdef _WIN32
    int actual_size=(int)sizeof(storage);
#else
    socklen_t actual_size=sizeof(storage);
#endif
    if(getsockname(server->listener,(struct sockaddr *)&storage,&actual_size)!=0) goto failed;
    server->port=family==AF_INET?ntohs(v4->sin_port):ntohs(v6->sin6_port); return ticket;
invalid:
    snprintf(server->error,sizeof(server->error),"bind requires a numeric IP address, valid port, and explicit non-loopback option"); server->status=2; return ticket;
failed:
    freak_http_close_socket(&server->listener); snprintf(server->error,sizeof(server->error),"could not bind/listen HTTP socket"); server->status=2; return ticket;
}
int64_t freak_http_server_open(int64_t port) { return freak_http_server_bind(freak_word_lit("127.0.0.1"),port,0); }
int64_t freak_http_server_status(int64_t ticket) { freak_http_server *server=freak_http_require_server(ticket); return freak_http_stopping(server)?1:server->status; }
freak_word freak_http_server_error(int64_t ticket) { return freak_word_copy_cstr(freak_http_require_server(ticket)->error); }
int64_t freak_http_server_local_port(int64_t ticket) { return freak_http_require_server(ticket)->port; }
static freak_http_server *freak_http_configurable(int64_t ticket) { freak_http_server *server=freak_http_require_server(ticket); if(server->active) freak_http_fail("cannot change options while a request is active"); server->next_sweep=0; /* deadlines may move earlier */ return server; }
void freak_http_server_set_limits(int64_t ticket,int64_t line,int64_t headers,int64_t count,int64_t body) {
    freak_http_server *server=freak_http_configurable(ticket);
    if(line<16 || line>65536 || headers<16 || headers>1048576 || count<1 || count>4096 || body<0 || body>67108864) freak_http_fail("invalid HTTP size limits");
    server->limits.line=(size_t)line; server->limits.headers=(size_t)headers; server->limits.count=(size_t)count; server->limits.body=(size_t)body;
}
void freak_http_server_set_timeouts(int64_t ticket,int64_t header,int64_t body,int64_t idle) {
    freak_http_server *server=freak_http_configurable(ticket);
    if(header<1 || header>3600000 || body<1 || body>3600000 || idle<1 || idle>3600000) freak_http_fail("invalid HTTP timeouts");
    server->limits.header_ms=(uint64_t)header; server->limits.body_ms=(uint64_t)body; server->limits.idle_ms=(uint64_t)idle;
}
void freak_http_server_set_chunk_limits(int64_t ticket,int64_t metadata,int64_t trailers) {
    freak_http_server *server=freak_http_configurable(ticket);
    if(metadata<4 || metadata>1048576 || trailers<2 || trailers>1048576) freak_http_fail("invalid HTTP chunk limits");
    server->limits.chunk_metadata=(size_t)metadata; server->limits.trailers=(size_t)trailers;
}
void freak_http_server_set_keep_alive(int64_t ticket,int64_t idle_ms,int64_t max_requests) {
    freak_http_server *server=freak_http_configurable(ticket);
    if(idle_ms<1 || idle_ms>3600000 || max_requests<0 || max_requests>1000000000) freak_http_fail("invalid HTTP keep-alive options");
    server->keep_alive_ms=(uint64_t)idle_ms; server->keep_alive_requests=(size_t)max_requests;
}
void freak_http_server_set_max_connections(int64_t ticket,int64_t count) {
    freak_http_server *server=freak_http_configurable(ticket);
    if(count<1 || count>1048576) freak_http_fail("invalid HTTP connection limit");
    server->max_connections=(size_t)count;
}
void freak_http_server_set_workers(int64_t ticket,int64_t count) {
    freak_http_server *server=freak_http_configurable(ticket);
    if(count<0 || count>FREAK_HTTP_MAX_WORKERS) freak_http_fail("invalid HTTP worker count");
    if(server->started || server->spawned) freak_http_fail("workers must be set before the first next_request");
    if(server->worker_index) return; /* an adopted worker never spawns */
    server->workers=(int)count; server->workers_set=true;
}
int64_t freak_http_server_worker_index(int64_t ticket) { return freak_http_require_server(ticket)->worker_index; }
void freak_http_server_stop(int64_t ticket) { atomic_store_explicit(&freak_http_require_server(ticket)->stopping,true,memory_order_release); }

/* ── Worker processes ─────────────────────────────────────────────────── */
static int freak_http_cpu_count(void) {
#ifdef _WIN32
    SYSTEM_INFO info; GetSystemInfo(&info); return info.dwNumberOfProcessors>0?(int)info.dwNumberOfProcessors:1;
#else
    long count=sysconf(_SC_NPROCESSORS_ONLN); return count>0?(int)count:1;
#endif
}
static void freak_http_stop_children(freak_http_server *server) {
#ifdef _WIN32
    for(int i=1;i<FREAK_HTTP_MAX_WORKERS;i++) if(server->children[i]) { TerminateProcess(server->children[i],0); WaitForSingleObject(server->children[i],2000); CloseHandle(server->children[i]); server->children[i]=NULL; }
    if(server->job) { CloseHandle(server->job); server->job=NULL; }
    if(server->parent_process) { CloseHandle(server->parent_process); server->parent_process=NULL; }
    if(server->accept_lock) { CloseHandle(server->accept_lock); server->accept_lock=NULL; }
#else
    bool any=false;
    for(int i=1;i<FREAK_HTTP_MAX_WORKERS;i++) if(server->children[i]>0) { kill(server->children[i],SIGTERM); any=true; }
    if(!any) return;
    uint64_t deadline=freak_http_now_ms()+2000;
    for(;;) {
        bool waiting=false;
        for(int i=1;i<FREAK_HTTP_MAX_WORKERS;i++) if(server->children[i]>0) {
            pid_t done=waitpid(server->children[i],NULL,WNOHANG);
            if(done==server->children[i] || (done<0 && errno==ECHILD)) server->children[i]=0; else waiting=true;
        }
        if(!waiting) return;
        if(freak_http_now_ms()>=deadline) {
            for(int i=1;i<FREAK_HTTP_MAX_WORKERS;i++) if(server->children[i]>0) { kill(server->children[i],SIGKILL); waitpid(server->children[i],NULL,0); server->children[i]=0; }
            return;
        }
        freak_time_sleep(5);
    }
#endif
}
#ifdef _WIN32
static bool freak_http_spawn_worker(freak_http_server *server,int index) {
    if(!server->job) {
        server->job=CreateJobObjectW(NULL,NULL); if(!server->job) return false;
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits; memset(&limits,0,sizeof(limits));
        limits.BasicLimitInformation.LimitFlags=JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        if(!SetInformationJobObject(server->job,JobObjectExtendedLimitInformation,&limits,sizeof(limits))) { CloseHandle(server->job); server->job=NULL; return false; }
    }
    if(!server->accept_lock) { server->accept_lock=CreateMutexW(NULL,FALSE,NULL); if(!server->accept_lock) return false; }
    char value[512]; snprintf(value,sizeof(value),"%llu|%llu|%d|%d|%d|%d|%lu|%s",(unsigned long long)server->listener,(unsigned long long)(uintptr_t)server->accept_lock,server->requested_port,server->port,server->family,index,(unsigned long)GetCurrentProcessId(),server->address);
    HANDLE handles[5]; int count=0; handles[count++]=(HANDLE)server->listener; handles[count++]=server->accept_lock;
    HANDLE standard[3]={GetStdHandle(STD_INPUT_HANDLE),GetStdHandle(STD_OUTPUT_HANDLE),GetStdHandle(STD_ERROR_HANDLE)};
    for(int i=0;i<3;i++) { if(standard[i] && standard[i]!=INVALID_HANDLE_VALUE && SetHandleInformation(standard[i],HANDLE_FLAG_INHERIT,HANDLE_FLAG_INHERIT)) { bool seen=false; for(int j=0;j<count;j++) if(handles[j]==standard[i]) seen=true; if(!seen) handles[count++]=standard[i]; } else standard[i]=NULL; }
    if(!SetHandleInformation((HANDLE)server->listener,HANDLE_FLAG_INHERIT,HANDLE_FLAG_INHERIT) || !SetHandleInformation(server->accept_lock,HANDLE_FLAG_INHERIT,HANDLE_FLAG_INHERIT)) return false;
    SIZE_T size=0; InitializeProcThreadAttributeList(NULL,1,0,&size);
    LPPROC_THREAD_ATTRIBUTE_LIST attributes=(LPPROC_THREAD_ATTRIBUTE_LIST)HeapAlloc(GetProcessHeap(),0,size);
    bool ok=attributes && InitializeProcThreadAttributeList(attributes,1,0,&size) && UpdateProcThreadAttribute(attributes,0,PROC_THREAD_ATTRIBUTE_HANDLE_LIST,handles,count*sizeof(HANDLE),NULL,NULL);
    STARTUPINFOEXW startup; memset(&startup,0,sizeof(startup)); startup.StartupInfo.cb=sizeof(startup); startup.lpAttributeList=attributes;
    if(standard[0]||standard[1]||standard[2]) { startup.StartupInfo.dwFlags=STARTF_USESTDHANDLES; startup.StartupInfo.hStdInput=standard[0]; startup.StartupInfo.hStdOutput=standard[1]; startup.StartupInfo.hStdError=standard[2]; }
    PROCESS_INFORMATION process; memset(&process,0,sizeof(process));
    wchar_t module[32768]; DWORD length=GetModuleFileNameW(NULL,module,32768);
    wchar_t *command=_wcsdup(GetCommandLineW());
    SetEnvironmentVariableA("FREAK_HTTP_WORKER_LISTENER",value);
    if(ok) ok=length>0 && length<32768 && command && CreateProcessW(module,command,NULL,NULL,TRUE,EXTENDED_STARTUPINFO_PRESENT|CREATE_SUSPENDED,NULL,NULL,&startup.StartupInfo,&process);
    SetEnvironmentVariableA("FREAK_HTTP_WORKER_LISTENER",NULL);
    SetHandleInformation((HANDLE)server->listener,HANDLE_FLAG_INHERIT,0); SetHandleInformation(server->accept_lock,HANDLE_FLAG_INHERIT,0);
    free(command); if(attributes) { DeleteProcThreadAttributeList(attributes); HeapFree(GetProcessHeap(),0,attributes); }
    if(!ok) return false;
    /* A worker outside the job could outlive the parent holding the port:
       never let one run. */
    if(!AssignProcessToJobObject(server->job,process.hProcess) || ResumeThread(process.hThread)==(DWORD)-1) {
        TerminateProcess(process.hProcess,1); CloseHandle(process.hThread); CloseHandle(process.hProcess); return false;
    }
    CloseHandle(process.hThread);
    server->children[index]=process.hProcess; return true;
}
#else
static void freak_http_become_child(freak_http_server *server,int index,pid_t parent) {
    server->worker_index=index; server->workers=1; server->parent_pid=parent;
    for(int i=0;i<FREAK_HTTP_MAX_WORKERS;i++) server->children[i]=0;
#ifdef __linux__
    prctl(PR_SET_PDEATHSIG,SIGTERM);
#endif
    if(getppid()!=parent) _exit(0);
    /* The epoll instance is shared with the parent until we drop our
       reference: close it before touching connections, so destroying them
       below cannot remove the parent's interest in its own sockets. */
#if defined(FREAK_HTTP_EPOLL)
    freak_http_poller_close(server);
#elif defined(FREAK_HTTP_KQUEUE)
    server->poller=-1; /* kqueues are not inherited across fork */
#endif
    /* Inherited connections belong to the parent: drop our copies quietly. */
    while(server->conn_count) freak_http_conn_destroy(server->conns[server->conn_count-1]);
    while(server->ready_head) { freak_http_request *request=server->ready_head; server->ready_head=request->ready_next; request->conn=NULL; if(!request->slot) freak_http_free_request(request); }
    server->ready_tail=NULL; server->detached_queued=0; server->hot=NULL; server->held=NULL; freak_http_bury(server);
    server->listener_armed=false;
    /* the parent's oni are retired below: no server may keep one as a
       parked acceptor, or a later kick could hit a reused oni slot */
    for(size_t s=0;s<freak_http_server_slots;s++) freak_http_servers[s]->parked_count=0;
    /* A respawned worker resumes inside a running loop: give it its own. */
    if(!freak_http_poller_open(server) || !freak_http_listener_arm(server,true)) _exit(1); /* the parent respawns it */
    freak_oni_after_fork();
}
static bool freak_http_spawn_worker(freak_http_server *server,int index) {
    fflush(NULL); pid_t parent=getpid(); pid_t child=fork();
    if(child<0) return false;
    if(child==0) { freak_http_become_child(server,index,parent); return true; }
    server->children[index]=child; return true;
}
#endif
static void freak_http_supervise(freak_http_server *server,uint64_t now) {
    if(server->worker_index) {
#ifdef _WIN32
        if(server->parent_process && WaitForSingleObject(server->parent_process,0)==WAIT_OBJECT_0) atomic_store_explicit(&server->stopping,true,memory_order_release);
#else
        if(server->parent_pid && getppid()!=server->parent_pid) atomic_store_explicit(&server->stopping,true,memory_order_release);
#endif
        return;
    }
    if(freak_http_stopping(server)) return;
    for(int i=1;i<server->workers && i<FREAK_HTTP_MAX_WORKERS;i++) {
#ifdef _WIN32
        if(server->children[i] && WaitForSingleObject(server->children[i],0)==WAIT_OBJECT_0) { CloseHandle(server->children[i]); server->children[i]=NULL; server->respawn_after[i]=now+1000; }
        if(!server->children[i] && now>=server->respawn_after[i]) { if(!freak_http_spawn_worker(server,i)) server->respawn_after[i]=now+1000; }
#else
        if(server->children[i]>0) { pid_t done=waitpid(server->children[i],NULL,WNOHANG); if(done==server->children[i] || (done<0 && errno==ECHILD)) { server->children[i]=0; server->respawn_after[i]=now+1000; } }
        if(!server->children[i] && now>=server->respawn_after[i]) {
            if(!freak_http_spawn_worker(server,i)) server->respawn_after[i]=now+1000;
            else if(server->worker_index) return; /* this is the new child */
        }
#endif
    }
}
#if defined(__GLIBC__)
#include <malloc.h>
#endif
/* glibc gives every allocation of 128 KiB and up its own mmap and trims the
   heap top eagerly, so a server holding many request bodies at once faults
   in fresh pages for each one (128 KiB uploads ran at half speed). Serve
   them from the heap and keep up to 64 MiB of freed heap for reuse, unless
   the user tuned malloc through the environment. */
static void freak_http_tune_malloc(void) {
#if defined(__GLIBC__) && defined(M_MMAP_THRESHOLD) && defined(M_TRIM_THRESHOLD)
    static bool tuned=false; if(tuned) return; tuned=true;
    const char *tunables=getenv("GLIBC_TUNABLES");
    if((tunables && strstr(tunables,"malloc.")) || getenv("MALLOC_MMAP_THRESHOLD_") || getenv("MALLOC_TRIM_THRESHOLD_")) return;
    mallopt(M_MMAP_THRESHOLD,4*1024*1024); mallopt(M_TRIM_THRESHOLD,64*1024*1024);
#endif
}
static bool freak_http_start(freak_http_server *server) {
#ifndef _WIN32
    /* A peer that vanishes mid-reply must cost one connection, not the
       worker. Like Rust and Go, a server ignores a default SIGPIPE so EPIPE
       reaches the connection on every send path; a disposition the program
       chose itself is left alone. */
    struct sigaction pipe_action;
    if(sigaction(SIGPIPE,NULL,&pipe_action)==0 && !(pipe_action.sa_flags&SA_SIGINFO) && pipe_action.sa_handler==SIG_DFL) signal(SIGPIPE,SIG_IGN);
#endif
    freak_http_tune_malloc();
    /* Workers spawn once. Startup is committed only when the poller and the
       listener registration are ready, so a failed start can be retried. */
    if(!server->spawned) {
    server->spawned=true;
    if(!server->workers_set) {
        const char *requested=getenv("FREAK_HTTP_WORKERS");
        if(requested && *requested) { char *end=NULL; long count=strtol(requested,&end,10); if(end && !*end && count>=0 && count<=FREAK_HTTP_MAX_WORKERS) server->workers=(int)count; }
    }
    if(server->workers==0) server->workers=freak_http_cpu_count();
    if(server->workers>FREAK_HTTP_MAX_WORKERS) server->workers=FREAK_HTTP_MAX_WORKERS;
#ifndef _WIN32
    struct rlimit files;
    if(getrlimit(RLIMIT_NOFILE,&files)==0 && files.rlim_cur!=RLIM_INFINITY && files.rlim_cur<server->max_connections+64) {
        rlim_t wanted=(rlim_t)server->max_connections+64; if(files.rlim_max!=RLIM_INFINITY && wanted>files.rlim_max) wanted=files.rlim_max;
        if(wanted>files.rlim_cur) { files.rlim_cur=wanted; setrlimit(RLIMIT_NOFILE,&files); }
    }
#endif
    if(!server->worker_index) for(int i=1;i<server->workers;i++) {
        if(!freak_http_spawn_worker(server,i)) server->respawn_after[i]=freak_http_now_ms()+1000;
        else if(server->worker_index) break; /* child: stop spawning */
    }
    }
#if defined(FREAK_HTTP_EPOLL) || defined(FREAK_HTTP_KQUEUE)
    if(server->poller<0 && !freak_http_poller_open(server)) return false;
#endif
    if(!freak_http_listener_arm(server,true)) return false;
    freak_oni_poll_hook=freak_http_poll_hook;
    server->started=true; return true;
}
void freak_http_server_close(int64_t ticket) {
    freak_http_server *server=freak_http_require_server(ticket); atomic_store_explicit(&server->stopping,true,memory_order_release);
    if(!server->worker_index) freak_http_stop_children(server);
#ifdef _WIN32
    else {
        if(server->parent_process) { CloseHandle(server->parent_process); server->parent_process=NULL; }
        if(server->accept_lock) { CloseHandle(server->accept_lock); server->accept_lock=NULL; }
    }
#endif
    for(freak_http_conn *conn=server->held;conn;conn=conn->held_next) if(!conn->dead && conn->held) { conn->held=false; if(conn->writable) (void)freak_http_flush(conn); }
    while(server->conn_count) freak_http_conn_destroy(server->conns[server->conn_count-1]);
    while(server->ready_head) { freak_http_request *request=server->ready_head; server->ready_head=request->ready_next; request->conn=NULL; if(!request->slot) freak_http_free_request(request); }
    server->ready_tail=NULL; server->detached_queued=0; freak_http_bury(server);
    freak_http_close_socket(&server->listener); freak_http_poller_retire(server);
    freak_http_free(server->conns); server->conns=NULL; server->conn_capacity=0;
    /* parked acceptors wake, see the server gone and get a failed request */
    freak_http_kick_all_acceptors(server); freak_http_free(server->parked); server->parked=NULL; server->parked_capacity=0;
    for(size_t i=0;i<freak_http_request_slots;i++) {
        freak_http_request *request=freak_http_requests[i].request;
        if(request && request->server==ticket) { request->conn=NULL; request->socket=FREAK_INVALID_NATIVE_SOCKET; if(!request->responded) freak_http_error(request,503,"HTTP server closed"); }
    }
    server->in_use=false; freak_http_server_live--;
    /* With no server left nothing can borrow the shared output buffer, so
       give it back: a closed server keeps no 64 KiB buffer alive. */
    if(!freak_http_server_live) freak_http_request_cache_drain();
    if(!freak_http_server_live && freak_http_shared_out) { freak_http_free(freak_http_shared_out); freak_http_shared_out=NULL; }
}

/* ── Wire parsing (llhttp callbacks; unchanged admission policy) ──────── */
static bool freak_http_valid_host(const unsigned char *value,size_t length) {
    if(!length || length>320) return false;
    size_t host_length=length,port_start=length;
    if(value[0]=='[') {
        size_t end=1; while(end<length && value[end]!=']') end++;
        if(end==length || end==1 || end>=128) return false;
        char address[128]; memcpy(address,value+1,end-1); address[end-1]=0; struct in6_addr parsed;
        if(inet_pton(AF_INET6,address,&parsed)!=1) return false;
        if(end+1<length) { if(value[end+1]!=':') return false; port_start=end+2; }
    } else {
        const unsigned char *colon=memchr(value,':',length);
        if(colon) { host_length=(size_t)(colon-value); port_start=host_length+1; }
        if(!host_length || host_length>253) return false;
        /* ALPHA / DIGIT / "-" / "_", a bit per ASCII code. */
        static const uint64_t label_char[2]={UINT64_C(0x03ff200000000000),UINT64_C(0x07fffffe87fffffe)};
        size_t label=0;
        for(size_t i=0;i<host_length;i++) {
            unsigned char c=value[i];
            if(c=='.') { if(!label || value[i-1]=='-') return false; label=0; }
            else { if(c>=128 || !((label_char[c>>6]>>(c&63))&1) || (!label && c=='-') || ++label>63) return false; }
        }
        if(value[host_length-1]=='-') return false;
    }
    if(port_start<length) { unsigned port=0; for(size_t i=port_start;i<length;i++) { if(value[i]<'0'||value[i]>'9') return false; port=port*10+(value[i]-'0'); if(port>65535) return false; } if(!port) return false; }
    else if(port_start!=length || value[length-1]==':') return false;
    return true;
}
static void freak_http_trim(const freak_http_text *text,const unsigned char **bytes,size_t *length) {
    size_t begin=0,end=text->length; while(begin<end && (text->data[begin]==' '||text->data[begin]=='\t')) begin++;
    while(end>begin && (text->data[end-1]==' '||text->data[end-1]=='\t')) end--;
    *bytes=text->data?text->data+begin:NULL; *length=end-begin;
}
static int freak_http_on_method(llhttp_t *parser,const char *bytes,size_t length) {
    freak_http_request *request=parser->data;
    if(length>request->limits.line-request->method.length) { freak_http_error(request,414,"request line exceeds limit"); return -1; }
    freak_http_field_append(request,&request->method,bytes,length,request->limits.line); return 0;
}
static int freak_http_on_target(llhttp_t *parser,const char *bytes,size_t length) {
    freak_http_request *request=parser->data;
    if(length>request->limits.line-request->target.length) { freak_http_error(request,414,"request target exceeds limit"); return -1; }
    freak_http_field_append(request,&request->target,bytes,length,request->limits.line); return 0;
}
static int freak_http_on_field(llhttp_t *parser,const char *bytes,size_t length) {
    freak_http_request *request=parser->data;
    if(request->current_header<0) {
        if(request->header_count>=request->limits.count) { freak_http_error(request,431,"request has too many header fields"); return -1; }
        if(request->header_count==request->header_capacity) { size_t capacity=request->header_capacity?request->header_capacity*2:16; if(capacity>request->limits.count) capacity=request->limits.count; request->headers=freak_http_grow_headers(request->headers,request->header_inline,request->header_count,capacity); request->header_capacity=capacity; }
        freak_http_header *created=&request->headers[request->header_count]; created->name=(freak_http_text){0}; created->value=(freak_http_text){0};
        request->current_header=(int)request->header_count++; created->trailer=(parser->flags&F_TRAILING)!=0;
    }
    freak_http_text *name=&request->headers[request->current_header].name;
    if(length>request->limits.headers-name->length) { freak_http_error(request,431,"request header exceeds limit"); return -1; }
    freak_http_field_append(request,name,bytes,length,request->limits.headers);
    for(size_t i=name->length-length;i<name->length;i++) name->data[i]=freak_http_lower(name->data[i]); return 0;
}
static int freak_http_on_value(llhttp_t *parser,const char *bytes,size_t length) {
    freak_http_request *request=parser->data; if(request->current_header<0) { freak_http_error(request,400,"invalid header event"); return -1; }
    freak_http_text *value=&request->headers[request->current_header].value;
    if(length>request->limits.headers-value->length) { freak_http_error(request,431,"request header value exceeds limit"); return -1; }
    freak_http_field_append(request,value,bytes,length,request->limits.headers); return 0;
}
static bool freak_http_sensitive(const freak_http_text *name) {
    const char *blocked[]={"host","content-length","transfer-encoding","content-encoding","connection","expect","upgrade","authorization","proxy-authorization","cookie","trailer"};
    for(size_t i=0;i<sizeof(blocked)/sizeof(*blocked);i++) if(freak_http_equal(name->data,name->length,blocked[i])) return true; return false;
}
static int freak_http_on_value_complete(llhttp_t *parser) {
    freak_http_request *request=parser->data;
    if(request->current_header>=0) { freak_http_header *header=&request->headers[request->current_header]; if(header->trailer && freak_http_sensitive(&header->name)) { freak_http_error(request,400,"sensitive/framing trailer field is forbidden"); return -1; } }
    request->current_header=-1; return 0;
}
static int freak_http_on_headers(llhttp_t *parser) {
    freak_http_request *request=parser->data;
    if(parser->http_major!=1 || parser->http_minor>1) { freak_http_error(request,505,"HTTP version is unsupported"); return -1; }
    if(parser->method==HTTP_CONNECT || parser->upgrade || (parser->flags&F_UPGRADE)) { freak_http_error(request,501,"CONNECT and protocol upgrades are unsupported"); return -1; }
    if(!request->target.length || request->target.data[0]!='/') { freak_http_error(request,400,"only origin-form request targets are supported"); return -1; }
    for(size_t i=0;i<request->target.length;i++) {
        unsigned char c=request->target.data[i];
        if(c<33 || c>126 || c=='#' || (c=='%' && (i+2>=request->target.length || !freak_http_hex(request->target.data[i+1]) || !freak_http_hex(request->target.data[i+2])))) { freak_http_error(request,400,"invalid request target"); return -1; }
        if(c=='%') i+=2;
    }
    size_t hosts=0,lengths=0,transfers=0,expects=0;
    for(size_t i=0;i<request->header_count;i++) {
        freak_http_header *header=&request->headers[i]; const freak_http_text *name=&header->name;
        /* Only these five names matter here; their lengths tell them apart. */
        if(name->length!=4 && name->length!=6 && name->length!=14 && name->length!=16 && name->length!=17) continue;
        const unsigned char *value; size_t length; freak_http_trim(&header->value,&value,&length);
        if(FREAK_HTTP_NAME_IS(name,"host")) { hosts++; if(!freak_http_valid_host(value,length)) { freak_http_error(request,400,"invalid Host header"); return -1; } }
        else if(FREAK_HTTP_NAME_IS(name,"content-length")) lengths++;
        else if(FREAK_HTTP_NAME_IS(name,"transfer-encoding")) { transfers++; if(!freak_http_equal(value,length,"chunked")) { freak_http_error(request,501,"unsupported transfer coding"); return -1; } }
        else if(FREAK_HTTP_NAME_IS(name,"content-encoding")) { if(!freak_http_equal(value,length,"identity")) { freak_http_error(request,501,"unsupported content coding"); return -1; } }
        else if(FREAK_HTTP_NAME_IS(name,"expect")) { expects++; if(!freak_http_equal(value,length,"100-continue")) { freak_http_error(request,417,"unsupported expectation"); return -1; } request->expect_continue=true; }
    }
    if(hosts>1 || (parser->http_minor==1 && hosts!=1)) { freak_http_error(request,400,"HTTP/1.1 requires exactly one Host header"); return -1; }
    if(lengths>1 || transfers>1 || (lengths && transfers)) { freak_http_error(request,400,"ambiguous request framing"); return -1; }
    if(expects>1) { freak_http_error(request,417,"duplicate expectation"); return -1; }
    if((parser->flags&F_CONTENT_LENGTH) && parser->content_length>request->limits.body) { freak_http_error(request,413,"request body exceeds limit"); return -1; }
    /* A small declared body is buffered in one allocation, not grown by
       doubling. Larger ones grow as bytes arrive: a client that declares a
       big body and sends nothing must not pin limits.body per connection. */
    if((parser->flags&F_CONTENT_LENGTH) && parser->content_length>0) {
        size_t reserve=parser->content_length<FREAK_HTTP_BODY_PRERESERVE?(size_t)parser->content_length:FREAK_HTTP_BODY_PRERESERVE;
        if(!request->body) request->body=freak_byte_buffer_with_capacity((int64_t)reserve);
        else { freak_byte_buffer_record *body=freak_byte_buffer_require(request->body,"HTTP decoded body"); if(body->capacity<body->length+reserve) freak_byte_buffer_reserve_exact(body,body->length+reserve,true); }
    }
    request->headers_done=true; request->chunk_line=(parser->flags&F_CHUNKED)!=0; request->persistent=llhttp_should_keep_alive(parser)!=0; return 0;
}
static size_t freak_http_body_length(freak_http_request *request) { return request->body?freak_byte_buffer_require(request->body,"HTTP decoded body")->length:0; }
static int freak_http_on_body(llhttp_t *parser,const char *bytes,size_t length) {
    freak_http_request *request=parser->data;
    if(length>request->limits.body-freak_http_body_length(request)) { freak_http_error(request,413,"decoded request body exceeds limit"); return -1; }
    if(!request->body) request->body=freak_byte_buffer_new();
    freak_byte_buffer_record *body=freak_byte_buffer_require(request->body,"HTTP decoded body");
    /* Read in place (see the READ state): the bytes are already there. */
    if(body->status==FREAK_BYTE_BUFFER_OK && body->data && (const uint8_t *)bytes==body->data+body->length && length<=body->capacity-body->length) { body->length+=length; return 0; }
    freak_byte_buffer_append_bytes(body,(const uint8_t *)bytes,length); return 0;
}
static int freak_http_on_chunk(llhttp_t *parser) {
    freak_http_request *request=parser->data;
    if(parser->content_length>request->limits.body-freak_http_body_length(request)) { freak_http_error(request,413,"chunk exceeds remaining request body limit"); return -1; }
    request->chunk_line=false; return 0;
}
static int freak_http_on_chunk_complete(llhttp_t *parser) { freak_http_request *request=parser->data; request->chunk_line=(parser->flags&F_TRAILING)==0; return 0; }
static int freak_http_on_complete(llhttp_t *parser) { freak_http_request *request=parser->data; request->message_done=true; request->persistent=request->persistent && llhttp_should_keep_alive(parser)!=0; return HPE_PAUSED; }

static const char *freak_http_reason(int status) {
    switch(status) { case 200:return "OK";case 201:return "Created";case 204:return "No Content";case 205:return "Reset Content";case 206:return "Partial Content";case 304:return "Not Modified";case 400:return "Bad Request";case 404:return "Not Found";case 405:return "Method Not Allowed";case 408:return "Request Timeout";case 413:return "Content Too Large";case 414:return "URI Too Long";case 416:return "Range Not Satisfiable";case 417:return "Expectation Failed";case 431:return "Request Header Fields Too Large";case 500:return "Internal Server Error";case 501:return "Not Implemented";case 503:return "Service Unavailable";case 505:return "HTTP Version Not Supported";default:return "Response"; }
}

/* ── Connection I/O ───────────────────────────────────────────────────── */
static bool freak_http_would_block(void) {
#ifdef _WIN32
    return WSAGetLastError()==WSAEWOULDBLOCK;
#else
    return errno==EAGAIN || errno==EWOULDBLOCK;
#endif
}
static long freak_http_send_some(freak_native_socket socket,const unsigned char *data,size_t length) {
    size_t wanted=length>INT_MAX?INT_MAX:length;
    for(;;) {
#ifdef _WIN32
        int sent=send(socket,(const char *)data,(int)wanted,0);
#else
        ssize_t sent=send(socket,(const char *)data,wanted,freak_tcp_socket_send_flags());
#endif
        if(sent<0 && freak_tcp_socket_error_is_interrupted()) continue;
        if(sent<0 && freak_http_would_block()) return 0;
        if(sent<=0) return -1;
        return (long)sent;
    }
}
static long freak_http_recv_some(freak_native_socket socket,unsigned char *data,size_t length) {
    for(;;) {
#ifdef _WIN32
        int received=recv(socket,(char *)data,(int)length,0);
#else
        ssize_t received=recv(socket,data,length,0);
#endif
        if(received<0 && freak_tcp_socket_error_is_interrupted()) continue;
        if(received<0 && freak_http_would_block()) return -2;
        if(received<0) return -1;
        return (long)received;
    }
}
/* Write as much queued output as the socket takes. false: connection failed. */
/* Output still queued for this connection, and one receive from it: the
   seams a TLS session can later stand behind. */
static bool freak_http_out_pending(freak_http_conn *conn) { return conn->out_offset<conn->out_length; }
static long freak_http_conn_recv(freak_http_conn *conn,unsigned char *data,size_t length) { return freak_http_recv_some(conn->socket,data,length); }
static bool freak_http_flush(freak_http_conn *conn) {
    while(conn->out_offset<conn->out_length && conn->writable) {
        long sent=freak_http_send_some(conn->socket,conn->out+conn->out_offset,conn->out_length-conn->out_offset);
        if(sent<0) return false;
        if(sent==0) { conn->writable=false; break; }
        conn->out_offset+=(size_t)sent; conn->write_idle=freak_http_now_ms()+conn->server->limits.idle_ms;
    }
    freak_http_queue_trim(&conn->out,&conn->out_length,&conn->out_offset);
    return true;
}
static void freak_http_queue_out(freak_http_conn *conn,const void *bytes,size_t length) { freak_http_queue_append(&conn->out,&conn->out_length,&conn->out_offset,bytes,length); }
static void freak_http_begin_read(freak_http_conn *conn,uint64_t now) {
    /* A connection that has not received request bytes has no request
       object. Acceptance and idle deadlines belong to the connection. */
    if(conn->request) freak_http_fail("request still attached before read");
    conn->state=FREAK_HTTP_CONN_READ;
    conn->idle_deadline=now+(conn->served?conn->server->keep_alive_ms:conn->server->limits.idle_ms);
    freak_http_due(conn->server,conn->idle_deadline);
    if(!conn->served) freak_http_due(conn->server,conn->accepted_at+conn->server->limits.header_ms);
}
static void freak_http_reject(freak_http_conn *conn) {
    freak_http_server *server=conn->server; freak_http_request *request=conn->request;
    conn->request=NULL; request->conn=NULL; request->socket=FREAK_INVALID_NATIVE_SOCKET; conn->held=false;
    freak_http_deliver(server,request); server->detached_queued++;
    if(freak_http_stopping(server)) { freak_http_conn_destroy(conn); return; }
    const char *reason=freak_http_reason(request->status); char response[512];
    int size=snprintf(response,sizeof(response),"HTTP/1.1 %d %s\r\nContent-Length: %zu\r\nContent-Type: text/plain; charset=utf-8\r\nConnection: close\r\n\r\n%s%s",request->status,reason,strlen(reason)+1,request->head_method?"":reason,request->head_method?"":"\n");
    if(size<=0 || (size_t)size>=sizeof(response)) { freak_http_conn_destroy(conn); return; }
    conn->in_length=conn->in_offset=0;
    uint64_t now=freak_http_now_ms();
    freak_http_queue_out(conn,response,(size_t)size); conn->close_after_write=true; conn->drain_after_write=true;
    conn->state=FREAK_HTTP_CONN_WRITE; conn->write_deadline=now+request->limits.idle_ms; conn->write_idle=now+request->limits.idle_ms; freak_http_due(server,conn->write_idle);
}
/* Fast path for the ordinary request: a whole bodyless GET or HEAD already in
   the buffer, in the strict form "METHOD /target HTTP/1.1 CRLF", then
   "Name: value CRLF" lines and an empty line. It applies the same admission
   rules as the llhttp path and only ever accepts a subset of what that path
   accepts. Anything else (a partial block, any framing, upgrade, expectation
   or coding header, Connection other than keep-alive, folding, unusual bytes,
   a limit that might be crossed) returns 0 without touching the request, and
   llhttp parses the same bytes from the start and reports the error. */
#define FREAK_HTTP_FAST_HEADERS 32
static const unsigned char freak_http_token_table[256]={
    ['!']=1,['#']=1,['$']=1,['%']=1,['&']=1,['\'']=1,['*']=1,['+']=1,['-']=1,['.']=1,['^']=1,['_']=1,['\x60']=1,['|']=1,['~']=1,
    ['0']=1,['1']=1,['2']=1,['3']=1,['4']=1,['5']=1,['6']=1,['7']=1,['8']=1,['9']=1,
    ['A']=1,['B']=1,['C']=1,['D']=1,['E']=1,['F']=1,['G']=1,['H']=1,['I']=1,['J']=1,['K']=1,['L']=1,['M']=1,['N']=1,['O']=1,['P']=1,['Q']=1,['R']=1,['S']=1,['T']=1,['U']=1,['V']=1,['W']=1,['X']=1,['Y']=1,['Z']=1,
    ['a']=1,['b']=1,['c']=1,['d']=1,['e']=1,['f']=1,['g']=1,['h']=1,['i']=1,['j']=1,['k']=1,['l']=1,['m']=1,['n']=1,['o']=1,['p']=1,['q']=1,['r']=1,['s']=1,['t']=1,['u']=1,['v']=1,['w']=1,['x']=1,['y']=1,['z']=1};
/* First index at or after i that is not visible ASCII, SP or HTAB. */
static size_t freak_http_value_end(const unsigned char *bytes,size_t i,size_t length) {
#ifdef FREAK_HTTP_SSE2
    const __m128i space=_mm_set1_epi8(32),del=_mm_set1_epi8(127);
    while(length-i>=16) {
        __m128i v=_mm_loadu_si128((const __m128i *)(const void *)(bytes+i));
        /* Signed compare: catches 0..31 and every byte of 128 and above. */
        int stop=_mm_movemask_epi8(_mm_or_si128(_mm_cmplt_epi8(v,space),_mm_cmpeq_epi8(v,del)));
        if(!stop) { i+=16; continue; }
        i+=(size_t)__builtin_ctz((unsigned)stop);
        if(bytes[i]!='\t') return i;
        i++;
    }
#endif
    while(i<length && ((bytes[i]>=32 && bytes[i]<127) || bytes[i]=='\t')) i++;
    return i;
}
static size_t freak_http_fast_request(freak_http_conn *conn,const unsigned char *bytes,size_t length,uint64_t tick) {
    freak_http_request *request=conn->request;
    size_t method_length,at;
    if(length>=16 && memcmp(bytes,"GET /",5)==0) method_length=3;
    else if(length>=17 && memcmp(bytes,"HEAD /",6)==0) method_length=4;
    else return 0;
    if(tick>=request->header_deadline) return 0;
    size_t target=method_length+1;
    for(at=target;at<length;at++) {
        unsigned char c=bytes[at];
        if(c==' ') break;
        if(c<33 || c>126 || c=='#') return 0;
        if(c=='%') { if(at+2>=length || !freak_http_hex(bytes[at+1]) || !freak_http_hex(bytes[at+2])) return 0; at+=2; }
    }
    size_t target_length=at-target;
    if(length-at<11 || memcmp(bytes+at," HTTP/1.1\r\n",11)!=0) return 0;
    at+=11;
    size_t line=at;
    if(line>request->limits.line) return 0;
    struct { uint32_t name,name_length,value,value_length; } fields[FREAK_HTTP_FAST_HEADERS];
    size_t count=0,hosts=0;
    for(;;) {
        if(length-at<2) return 0;
        if(bytes[at]=='\r') { if(bytes[at+1]!='\n') return 0; at+=2; break; }
        if(count==FREAK_HTTP_FAST_HEADERS || count>=request->limits.count) return 0;
        size_t name=at; while(at<length && freak_http_token_table[bytes[at]]) at++;
        size_t name_length=at-name;
        if(!name_length || at>=length || bytes[at]!=':') return 0;
        at++; while(at<length && (bytes[at]==' ' || bytes[at]=='\t')) at++;
        size_t value=at;
        /* One pass to the CR: visible ASCII, SP and HTAB only. */
        size_t end=freak_http_value_end(bytes,value,length);
        size_t value_length=end-value;
        if(!value_length || end+1>=length || bytes[end]!='\r' || bytes[end+1]!='\n') return 0;
        if(bytes[end-1]==' ' || bytes[end-1]=='\t') return 0;
        const unsigned char *n=bytes+name;
        switch(name_length) {
        case 4: if(freak_http_equal(n,4,"host")) {
            if(hosts++) return 0;
            /* A keep-alive connection repeats the same Host: validate it once. */
            if(value_length!=conn->host_length || memcmp(conn->host,bytes+value,value_length)!=0) {
                if(!freak_http_valid_host(bytes+value,value_length)) return 0;
                if(value_length<=sizeof(conn->host)) { memcpy(conn->host,bytes+value,value_length); conn->host_length=(uint8_t)value_length; }
            }
        } break;
        case 6: if(freak_http_equal(n,6,"expect")) return 0; break;
        case 7: if(freak_http_equal(n,7,"upgrade") || freak_http_equal(n,7,"trailer")) return 0; break;
        case 10: if(freak_http_equal(n,10,"connection") && !freak_http_equal(bytes+value,value_length,"keep-alive")) return 0; break;
        case 14: if(freak_http_equal(n,14,"content-length")) return 0; break;
        case 16: if(freak_http_equal(n,16,"content-encoding") || freak_http_equal(n,16,"proxy-connection")) return 0; break;
        case 17: if(freak_http_equal(n,17,"transfer-encoding")) return 0; break;
        }
        fields[count].name=(uint32_t)name; fields[count].name_length=(uint32_t)name_length;
        fields[count].value=(uint32_t)value; fields[count].value_length=(uint32_t)value_length;
        count++; at=end+2;
        if(at-line>request->limits.headers) return 0;
    }
    if(hosts!=1 || at-line>request->limits.headers) return 0;
    /* Admitted: the block is copied once and every field points into it. */
    if(at>request->arena_capacity) {
        size_t capacity=request->arena_capacity; while(capacity<at) capacity*=2;
        request->arena=freak_http_allocate(capacity); request->arena_capacity=capacity;
    }
    unsigned char *arena=request->arena; memcpy(arena,bytes,at); request->arena_length=at;
    request->method=(freak_http_text){arena,method_length};
    request->target=(freak_http_text){arena+target,target_length};
    if(count>request->header_capacity) { request->headers=freak_http_grow_headers(request->headers,request->header_inline,0,count); request->header_capacity=count; }
    for(size_t i=0;i<count;i++) {
        freak_http_header *header=&request->headers[i];
        header->name=(freak_http_text){arena+fields[i].name,fields[i].name_length};
        header->value=(freak_http_text){arena+fields[i].value,fields[i].value_length};
        header->trailer=false;
        for(size_t j=0;j<header->name.length;j++) header->name.data[j]=freak_http_lower(header->name.data[j]);
    }
    request->header_count=count;
    request->line_wire=line; request->header_wire=at-line; request->raw_wire=at;
    request->head_method=method_length==4;
    request->line_done=request->headers_done=request->message_done=request->persistent=true;
    request->body_deadline=tick+request->limits.body_ms;
    /* A complete bodyless request is immediately queued, never swept in
       READ again. Do not schedule an already discharged body deadline. */
    return at;
}
/* Feed bytes one at a time so every wire budget is exact. Returns consumed. */
static size_t freak_http_feed(freak_http_conn *conn,const unsigned char *bytes,size_t length,uint64_t tick) {
    freak_http_request *request=conn->request;
    if(!request->started) {
        /* Limits apply from the first byte, so settings changed while the
           connection sat idle reach its next request. The first request's
           header budget runs from acceptance; later ones from their first byte. */
        request->started=true; request->limits=conn->server->limits;
        request->header_deadline=(conn->served?tick:conn->accepted_at)+request->limits.header_ms;
        request->idle_deadline=tick+request->limits.idle_ms;
        size_t fast=freak_http_fast_request(conn,bytes,length,tick);
        if(fast) return fast;
        /* Incomplete or non-fast input is still subject to the same header,
           body and idle deadlines. Schedule before entering the slow parser. */
        freak_http_due(conn->server,request->header_deadline);
        freak_http_due(conn->server,request->idle_deadline);
    }
    request->idle_deadline=tick+request->limits.idle_ms; freak_http_due(conn->server,request->idle_deadline);
    if(!request->parser.data) { freak_http_init_settings(); llhttp_init(&request->parser,HTTP_REQUEST,&freak_http_settings); request->parser.data=request; }
    size_t i=0,n=1;
    /* Set once a scan finds no usable blank line in the rest of bytes: later lines
       of this call skip the scan, so a long header block costs one pass. */
    bool no_blank=false;
    for(;i<length && !request->status && !request->message_done;i+=n) {
        if(tick>=(request->headers_done?request->body_deadline:request->header_deadline)) { freak_http_error(request,408,"absolute HTTP request deadline exceeded"); break; }
        size_t raw_limit=request->limits.body*16+request->limits.line+request->limits.headers+request->limits.chunk_metadata+request->limits.trailers;
        /* Run llhttp over whole spans where the per-byte bookkeeping can't
           change mid-span: a content-length body up to its end, and a header
           line up to its LF. Anything that could cross a limit, the request
           line, chunked framing and trailers go a byte at a time as before. */
        n=1;
        if(!request->line_done && !request->headers_done) {
            /* The request line runs in one span up to its LF, cut where the
               line budget ends so the byte past it still meets the 414. */
            size_t budget=request->limits.line-request->line_wire;
            const unsigned char *lf=memchr(bytes+i,'\n',length-i);
            n=lf?(size_t)(lf-(bytes+i))+1:length-i;
            if(n>budget) n=budget?budget:1;
        } else if(request->headers_done) {
            if(!(request->parser.flags&(F_CHUNKED|F_TRAILING)) && !request->chunk_line && request->parser.content_length>1) {
                n=length-i; if((uint64_t)n>request->parser.content_length) n=(size_t)request->parser.content_length;
            }
        } else if(request->line_done) {
            /* All header lines up to the empty line that ends them go in one
               span when they fit the header budget; otherwise one line. */
            const unsigned char *lf=memchr(bytes+i,'\n',length-i);
            n=lf?(size_t)(lf-(bytes+i))+1:length-i;
            if(lf && n>2 && bytes[i]!='\n' && !no_blank) {
                const unsigned char *scan=lf,*end=bytes+length;
                while(scan) {
                    if(scan+1<end && scan[1]=='\n') { scan+=2; break; }
                    if(scan+2<end && scan[1]=='\r' && scan[2]=='\n') { scan+=3; break; }
                    scan=memchr(scan+1,'\n',(size_t)(end-(scan+1)));
                }
                /* No blank line, or one past the header budget: header_wire
                   grows by what each line consumes, so the block cannot fit
                   later in this call either. Fall back to one line at a time. */
                if(scan) { size_t block=(size_t)(scan-(bytes+i)); if(request->header_wire+block<=request->limits.headers) n=block; else no_blank=true; }
                else no_blank=true;
            }
            if(request->header_wire+n>request->limits.headers) n=1;
        }
        if(n>1 && request->raw_wire+n>raw_limit) n=1;
        if((request->raw_wire+=n)>raw_limit) { freak_http_error(request,413,"raw HTTP request exceeds framing budget"); break; }
        bool was_headers=request->headers_done;
        if(!was_headers) {
            if(!request->line_done) { if((request->line_wire+=n)>request->limits.line) { freak_http_error(request,414,"request line exceeds limit"); break; } }
            else if((request->header_wire+=n)>request->limits.headers) { freak_http_error(request,431,"request headers exceed limit"); break; }
        } else if(request->parser.flags&F_TRAILING) {
            if(++request->trailer_wire>request->limits.trailers) { freak_http_error(request,431,"request trailers exceed limit"); break; }
        } else if(request->chunk_line && ++request->chunk_wire>request->limits.chunk_metadata) { freak_http_error(request,413,"chunk framing/extensions exceed metadata limit"); break; }
        bool in_line=!was_headers && !request->line_done;
        llhttp_errno_t parsed=llhttp_execute(&request->parser,(const char *)bytes+i,n);
        bool failed=parsed!=HPE_OK && !(parsed==HPE_PAUSED && request->message_done);
        /* llhttp can recognize HEAD before its token ends. Only an accepted
           space confirms the method for a later parse/deadline rejection:
           within a span, a space before the byte llhttp stopped at. */
        if(in_line && !request->head_method && llhttp_get_method(&request->parser)==HTTP_HEAD) {
            size_t accepted=n;
            if(failed) { const char *at=llhttp_get_error_pos(&request->parser); accepted=at && at>=(const char *)bytes+i && at<=(const char *)bytes+i+n ? (size_t)(at-((const char *)bytes+i)) : 0; }
            if(accepted && memchr(bytes+i,' ',accepted)) request->head_method=true;
        }
        if(failed) { if(!request->status) freak_http_error(request,400,"malformed HTTP request framing"); break; }
        if(in_line && bytes[i+n-1]=='\n') request->line_done=true;
        if(!was_headers && request->headers_done) {
            request->body_deadline=tick+request->limits.body_ms; freak_http_due(conn->server,request->body_deadline);
            if(request->expect_continue && !request->message_done && ((request->parser.flags&F_CHUNKED)||request->parser.content_length)) {
                static const char interim[]="HTTP/1.1 100 Continue\r\n\r\n";
                freak_http_queue_out(conn,interim,sizeof(interim)-1);
            }
        }
    }
    return i;
}
static void freak_http_conclude(freak_http_conn *conn) {
    freak_http_request *request=conn->request;
    if(request->status) freak_http_reject(conn);
    else if(request->message_done) {
        conn->state=FREAK_HTTP_CONN_QUEUED;
        /* The run is bounded by count and by the poll clock: a slow handler
           moves the clock, so other connections wait at most one more turn. */
        if(conn->held && conn->run<FREAK_HTTP_PIPELINE_RUN-1 && conn->server->polled_ms-conn->run_ms<=1) { conn->run++; freak_http_deliver_next(conn->server,request); }
        else { conn->run=0; conn->run_ms=conn->server->polled_ms; freak_http_deliver(conn->server,request); }
    }
}
#if defined(__linux__) && !defined(FREAK_HTTP_NO_SENDFILE)
/* sendfile has no MSG_NOSIGNAL: a peer that vanished mid-download would
   raise SIGPIPE and kill the worker. Block it for the call and consume the
   one this call raised, so the failure reaches the connection instead. */
static ssize_t freak_http_sendfile_quiet(int socket,int file,off_t *offset,size_t count) {
    sigset_t pipe_set,previous; sigemptyset(&pipe_set); sigaddset(&pipe_set,SIGPIPE);
    sigprocmask(SIG_BLOCK,&pipe_set,&previous);
    ssize_t sent=sendfile(socket,file,offset,count); int error=errno;
    if(sent<0 && error==EPIPE && !sigismember(&previous,SIGPIPE)) {
        struct timespec zero={0,0};
        while(sigtimedwait(&pipe_set,NULL,&zero)<0 && errno==EINTR) {}
    }
    sigprocmask(SIG_SETMASK,&previous,NULL); errno=error; return sent;
}
#endif
/* Stream the next part of a file response once the queued head is out.
   Linux hands the file to the socket with sendfile; elsewhere one 64 KiB
   chunk at a time passes through the output queue. One call moves at most
   FREAK_HTTP_FILE_TURN bytes, so a reader that never pushes back cannot hold
   the loop: the caller requeues the rest behind other connections.
   false: connection failed. */
#define FREAK_HTTP_FILE_TURN ((uint64_t)512*1024)
#if defined(FREAK_HTTP_BSD_SENDFILE) || (defined(FREAK_HTTP_TEST_BSD_SENDFILE) && defined(__linux__))
#ifndef FREAK_HTTP_BSD_SENDFILE
#define FREAK_HTTP_BSD_SENDFILE 1
#endif
/* macOS sendfile: *sent is what went out even when it fails with EAGAIN or
   EINTR part way. Accepted sockets carry SO_NOSIGPIPE, so a vanished peer
   is an EPIPE here, not a signal. FREAK_HTTP_TEST_BSD_SENDFILE emulates
   these semantics with Linux sendfile so the pump is exercised there too. */
static int freak_http_sendfile_bsd(int file,int socket,uint64_t offset,uint64_t count,uint64_t *sent) {
#if defined(__APPLE__)
    off_t length=(off_t)count; int result=sendfile(file,socket,(off_t)offset,&length,NULL,0);
    *sent=length>0?(uint64_t)length:0; return result;
#else
    off_t at=(off_t)offset; ssize_t moved=freak_http_sendfile_quiet(socket,file,&at,(size_t)(count>(1u<<30)?(1u<<30):count));
    if(moved<0) { *sent=0; return -1; }
    *sent=(uint64_t)moved; if(moved>0 && (uint64_t)moved<count) { errno=EAGAIN; return -1; }
    return 0;
#endif
}
#endif
static bool freak_http_pump_file(freak_http_conn *conn) {
    uint64_t moved=0;
    while(conn->file_remaining && conn->writable && conn->out_offset==conn->out_length && moved<FREAK_HTTP_FILE_TURN) {
#if defined(__linux__) && !defined(FREAK_HTTP_NO_SENDFILE) && !defined(FREAK_HTTP_TEST_BSD_SENDFILE)
        uint64_t turn=FREAK_HTTP_FILE_TURN-moved;
        size_t wanted=conn->file_remaining>turn?(size_t)turn:(size_t)conn->file_remaining;
        off_t offset=(off_t)conn->file_offset;
        ssize_t sent=freak_http_sendfile_quiet(conn->socket,conn->file,&offset,wanted);
        if(sent<0 && errno==EINTR) continue;
        if(sent<0 && (errno==EAGAIN || errno==EWOULDBLOCK)) { conn->writable=false; break; }
        if(sent<=0) return false; /* a failed read or send, or the file shrank */
        conn->file_offset+=(uint64_t)sent; conn->file_remaining-=(uint64_t)sent; moved+=(uint64_t)sent;
        conn->write_idle=freak_http_now_ms()+conn->server->limits.idle_ms;
#elif defined(FREAK_HTTP_BSD_SENDFILE)
        uint64_t turn=FREAK_HTTP_FILE_TURN-moved,sent=0;
        uint64_t wanted=conn->file_remaining>turn?turn:conn->file_remaining;
        int result=freak_http_sendfile_bsd(conn->file,(int)conn->socket,conn->file_offset,wanted,&sent); int error=errno;
        if(sent>wanted) sent=wanted;
        if(sent) {
            conn->file_offset+=sent; conn->file_remaining-=sent; moved+=sent;
            conn->write_idle=freak_http_now_ms()+conn->server->limits.idle_ms;
        }
        if(result<0 && error==EINTR) continue;
        if(result<0 && (error==EAGAIN || error==EWOULDBLOCK)) { conn->writable=false; break; }
        if(result<0 || !sent) return false; /* a failed read or send, or the file shrank */
#else
        size_t wanted=conn->file_remaining>sizeof(freak_http_scratch)?sizeof(freak_http_scratch):(size_t)conn->file_remaining;
#ifdef _WIN32
        int got=_read(conn->file,freak_http_scratch,(unsigned)wanted);
#else
        ssize_t got=pread(conn->file,freak_http_scratch,wanted,(off_t)conn->file_offset);
        if(got<0 && errno==EINTR) continue;
#endif
        if(got<=0) return false;
        conn->file_offset+=(uint64_t)got; conn->file_remaining-=(uint64_t)got; moved+=(uint64_t)got;
        /* The output queue is empty here: send straight from the chunk and
           copy only what the socket did not take. */
        size_t offset=0;
        while(conn->writable && offset<(size_t)got) {
            long sent=freak_http_send_some(conn->socket,freak_http_scratch+offset,(size_t)got-offset);
            if(sent<0) return false;
            if(sent==0) conn->writable=false;
            else { offset+=(size_t)sent; conn->write_idle=freak_http_now_ms()+conn->server->limits.idle_ms; }
        }
        if(offset<(size_t)got) freak_http_queue_out(conn,freak_http_scratch+offset,(size_t)got-offset);
#endif
    }
    if(!conn->file_remaining) freak_http_close_file(conn);
    return true;
}
/* Deadlines are checked before new bytes are parsed, not only by the sweep:
   bytes that arrive late must not complete a request that already expired.
   1: an idle connection expired (close quietly); 2: a request expired (408). */
static int freak_http_read_expired(freak_http_conn *conn,uint64_t now) {
    freak_http_request *request=conn->request;
    if(!request || !request->started) {
        uint64_t first=conn->accepted_at+conn->server->limits.header_ms;
        return now>=conn->idle_deadline || (!conn->served && now>=first) ? 1 : 0;
    }
    uint64_t deadline=request->headers_done?request->body_deadline:request->header_deadline;
    return now>=deadline || now>=request->idle_deadline ? 2 : 0;
}
static void freak_http_after_write(freak_http_conn *conn,uint64_t now) {
    freak_http_kick_acceptor(conn->server);
    if(!conn->close_after_write) { conn->served++; freak_http_begin_read(conn,now); return; }
    if(conn->drain_after_write && !freak_http_stopping(conn->server)) {
#ifdef _WIN32
        if(shutdown(conn->socket,SD_SEND)!=0) { freak_http_conn_destroy(conn); return; }
#else
        if(shutdown(conn->socket,SHUT_WR)!=0) { freak_http_conn_destroy(conn); return; }
#endif
        /* Flush the complete reply before closing with unread trickle input.
           A peer cannot extend this fixed grace period or the discard budget. */
        uint64_t grace=conn->server->limits.idle_ms<50?conn->server->limits.idle_ms:50;
        conn->state=FREAK_HTTP_CONN_DRAIN; conn->drain_deadline=now+grace; conn->drained=0; freak_http_due(conn->server,conn->drain_deadline); return;
    }
    freak_http_conn_destroy(conn);
}
static void freak_http_mark_hot(freak_http_conn *conn) {
    if(conn->hot || conn->dead) return; conn->hot=true; conn->hot_next=conn->server->hot; conn->server->hot=conn;
    freak_http_kick_acceptor(conn->server);
}
static void freak_http_service(freak_http_conn *conn) {
    int round=0;
    for(;round<64 && !conn->dead;round++) {
        /* Once queued or in the application's turn, the loop has no read or
           write deadline to evaluate. Retain the old pending-output flush. */
        if ((conn->state==FREAK_HTTP_CONN_QUEUED || conn->state==FREAK_HTTP_CONN_APP) &&
            (conn->held || !freak_http_out_pending(conn) || !conn->writable)) return;
        uint64_t now=freak_http_now_ms();
        /* An expired write must not resume just because the socket woke up
           before the sweep saw the deadline. */
        if(conn->state==FREAK_HTTP_CONN_WRITE && (now>=conn->write_deadline || now>=conn->write_idle)) { freak_http_conn_destroy(conn); return; }
        if(!conn->held && freak_http_out_pending(conn) && conn->writable && !freak_http_flush(conn)) { freak_http_conn_destroy(conn); return; }
        switch(conn->state) {
        case FREAK_HTTP_CONN_WRITE:
            if(freak_http_out_pending(conn) && !conn->held) return;
            if(conn->file>=0) {
                if(!conn->writable) return;
                if(!freak_http_pump_file(conn)) { freak_http_conn_destroy(conn); return; }
                /* A turn's worth went out and the socket still takes more:
                   yield to the loop and come back through the hot list. */
                if(conn->file>=0) { if(conn->writable) freak_http_mark_hot(conn); return; }
                continue;
            }
            freak_http_after_write(conn,now); continue;
        case FREAK_HTTP_CONN_READ: {
            if(!conn->request || (!conn->request->status && !conn->request->message_done)) {
                int expired=freak_http_read_expired(conn,now);
                if(expired==1) { freak_http_conn_destroy(conn); return; }
                if(expired==2) { freak_http_error(conn->request,408,"HTTP request deadline exceeded"); freak_http_conclude(conn); continue; }
            }
            if(conn->in_offset<conn->in_length) {
                if(!conn->request) conn->request=freak_http_new_request(conn->server,conn);
                size_t used=freak_http_feed(conn,conn->in+conn->in_offset,conn->in_length-conn->in_offset,now);
                conn->in_offset+=used; freak_http_queue_trim(&conn->in,&conn->in_length,&conn->in_offset);
                if(conn->request->status || conn->request->message_done) { freak_http_conclude(conn); continue; }
            }
            /* The buffered requests are all answered: what was held goes now. */
            if(conn->held) { conn->held=false; continue; }
            if(!conn->readable) return;
            /* A declared body reads straight into its buffer, which on_headers
               sized for all of it: llhttp then hands back spans already in place. */
            unsigned char *into=freak_http_scratch; size_t room=sizeof(freak_http_scratch);
            freak_http_request *reading=conn->request;
            if(reading && reading->headers_done && !reading->message_done && !reading->status && reading->body && !reading->chunk_line && !(reading->parser.flags&(F_CHUNKED|F_TRAILING)) && reading->parser.content_length>0) {
                freak_byte_buffer_record *body=freak_byte_buffer_require(reading->body,"HTTP decoded body");
                size_t free_room=body->capacity-body->length;
                if(body->status==FREAK_BYTE_BUFFER_OK && free_room>0) {
                    into=body->data+body->length; room=free_room;
                    if((uint64_t)room>reading->parser.content_length) room=(size_t)reading->parser.content_length;
                    if(room>((size_t)1<<30)) room=(size_t)1<<30;
                }
            }
            long received=freak_http_conn_recv(conn,into,room);
            if(received==-2) { conn->readable=false; return; }
            if(received<=0) {
                conn->readable=false;
                if(!conn->request || !conn->request->started) { freak_http_conn_destroy(conn); return; }
                freak_http_error(conn->request,400,received==0?"incomplete HTTP request or reset peer":"HTTP socket read failed");
                freak_http_conclude(conn); continue;
            }
            /* A short plain read emptied the socket's queue: anything later
               raises a new edge, so skip the read that would only say EAGAIN. */
            /* After a reported hangup the EOF raises no new edge: read on to it. */
            if(!conn->peer_closed && (size_t)received<room) conn->readable=false;
            if(!conn->request) conn->request=freak_http_new_request(conn->server,conn);
            size_t used=freak_http_feed(conn,into,(size_t)received,now);
            if(used<(size_t)received && !conn->request->status) freak_http_queue_append(&conn->in,&conn->in_length,&conn->in_offset,into+used,(size_t)received-used);
            if(conn->request->status || conn->request->message_done) freak_http_conclude(conn);
            continue;
        }
        case FREAK_HTTP_CONN_DRAIN: {
            if(!conn->readable) return;
            size_t wanted=65536-conn->drained; if(wanted>sizeof(freak_http_scratch)) wanted=sizeof(freak_http_scratch);
            long received=freak_http_recv_some(conn->socket,freak_http_scratch,wanted);
            if(received==-2) { conn->readable=false; return; }
            if(received<=0) { freak_http_conn_destroy(conn); return; }
            conn->drained+=(size_t)received; if(conn->drained>=65536) { freak_http_conn_destroy(conn); return; }
            continue;
        }
        default: return; /* QUEUED/APP: the application's turn */
        }
    }
    /* Out of budget with an edge still pending: revisit without waiting. */
    if(!conn->dead) freak_http_mark_hot(conn);
}
/* Numeric text of an accepted peer. An IPv4 client on a dual-stack listener
   is reported as plain IPv4 rather than ::ffff:a.b.c.d. */
static void freak_http_peer_text(const struct sockaddr_storage *peer,char *text,size_t capacity,int *port) {
    text[0]=0; *port=0;
    if(peer->ss_family==AF_INET) {
        const struct sockaddr_in *v4=(const struct sockaddr_in *)peer;
        if(!inet_ntop(AF_INET,(void *)&v4->sin_addr,text,(socklen_t)capacity)) text[0]=0;
        *port=ntohs(v4->sin_port);
    } else if(peer->ss_family==AF_INET6) {
        const struct sockaddr_in6 *v6=(const struct sockaddr_in6 *)peer;
        static const unsigned char mapped[12]={0,0,0,0,0,0,0,0,0,0,0xff,0xff};
        const unsigned char *bytes=(const unsigned char *)&v6->sin6_addr;
        if(memcmp(bytes,mapped,12)==0) { if(!inet_ntop(AF_INET,(void *)(bytes+12),text,(socklen_t)capacity)) text[0]=0; }
        else if(!inet_ntop(AF_INET6,(void *)&v6->sin6_addr,text,(socklen_t)capacity)) text[0]=0;
        *port=ntohs(v6->sin6_port);
    }
}
static void freak_http_accept(freak_http_server *server) {
    for(int accepted=0;accepted<64;accepted++) {
        if(server->conn_count+server->detached_queued>=server->max_connections) { freak_http_listener_arm(server,false); freak_http_due(server,freak_http_now_ms()+FREAK_HTTP_SWEEP_MS); return; }
        struct sockaddr_storage peer; socklen_t peer_size=sizeof(peer); memset(&peer,0,sizeof(peer));
#if defined(__linux__)
        freak_native_socket socket_value=accept4(server->listener,(struct sockaddr *)&peer,&peer_size,SOCK_NONBLOCK|SOCK_CLOEXEC);
#elif defined(_WIN32)
        freak_native_socket socket_value;
        if(server->accept_lock) {
            /* Under the lock no other worker can take the connection between
               this readiness check and accept(), so accept() cannot block. */
            DWORD owned=WaitForSingleObject(server->accept_lock,0);
            if(owned!=WAIT_OBJECT_0 && owned!=WAIT_ABANDONED) return; /* another worker is accepting */
            WSAPOLLFD pending; pending.fd=server->listener; pending.events=POLLRDNORM; pending.revents=0;
            if(WSAPoll(&pending,1,0)<=0 || !(pending.revents&POLLRDNORM)) { ReleaseMutex(server->accept_lock); return; }
            socket_value=accept(server->listener,(struct sockaddr *)&peer,&peer_size);
            int error=WSAGetLastError(); ReleaseMutex(server->accept_lock); WSASetLastError(error);
        } else socket_value=accept(server->listener,(struct sockaddr *)&peer,&peer_size);
#else
        freak_native_socket socket_value=accept(server->listener,(struct sockaddr *)&peer,&peer_size);
#endif
        if(socket_value==FREAK_INVALID_NATIVE_SOCKET) {
            if(freak_tcp_socket_error_is_interrupted()) continue;
            if(freak_http_would_block()) return;
#ifndef _WIN32
            if(errno==ECONNABORTED || errno==EPROTO) continue;
#else
            if(WSAGetLastError()==WSAECONNRESET) continue;
#endif
            /* Out of descriptors or memory: back off instead of spinning. */
            freak_http_listener_arm(server,false); server->accept_pause_until=freak_http_now_ms()+50; freak_http_due(server,server->accept_pause_until); return;
        }
        freak_http_socket_live++;
        freak_tcp_socket_configure_no_sigpipe(socket_value);
#if defined(__linux__)
        bool configured=true;
#else
        bool configured=freak_http_nonblocking(socket_value);
#endif
        int enabled=1; setsockopt(socket_value,IPPROTO_TCP,TCP_NODELAY,(const char *)&enabled,sizeof(enabled));
        if(!configured) { freak_http_close_socket(&socket_value); continue; }
        freak_http_conn *conn=freak_http_allocate(sizeof(freak_http_conn));
        conn->socket=socket_value; conn->server=server; conn->readable=true; conn->writable=true; conn->file=-1; conn->accepted_at=freak_http_now_ms();
        freak_http_peer_text(&peer,conn->peer_ip,sizeof(conn->peer_ip),&conn->peer_port);
        if(server->conn_count==server->conn_capacity) { size_t next=server->conn_capacity?server->conn_capacity*2:64; server->conns=freak_http_grow(server->conns,next*sizeof(*server->conns)); server->conn_capacity=next; }
        conn->index=server->conn_count; server->conns[server->conn_count++]=conn; freak_http_connection_live++;
        freak_http_begin_read(conn,freak_http_now_ms());
        if(!freak_http_poller_add(conn)) { freak_http_conn_destroy(conn); continue; }
        freak_http_service(conn);
    }
    /* The batch ended with connections still in the backlog: the listener
       is level-triggered and raises no new edge for them, so poll again. */
    server->drained=false;
}
/* Expire what is due, and set next_sweep to the earliest deadline left:
   with thousands of idle keep-alive connections the loop runs when one can
   expire, not every FREAK_HTTP_SWEEP_MS. */
static void freak_http_sweep(freak_http_server *server,uint64_t now) {
    server->next_sweep=UINT64_MAX;
    for(size_t i=server->conn_count;i>0;i--) {
        if(i>server->conn_count) continue; /* a destroy moved the tail */
        freak_http_conn *conn=server->conns[i-1];
        switch(conn->state) {
        case FREAK_HTTP_CONN_READ: {
            int expired=freak_http_read_expired(conn,now);
            if(expired==1) { freak_http_conn_destroy(conn); break; }
            if(expired==2) { freak_http_error(conn->request,408,"HTTP request deadline exceeded"); freak_http_reject(conn); if(!conn->dead) freak_http_service(conn); break; }
            freak_http_request *request=conn->request;
            if(!request || !request->started) { freak_http_due(server,conn->idle_deadline); if(!conn->served) freak_http_due(server,conn->accepted_at+server->limits.header_ms); }
            else { freak_http_due(server,request->headers_done?request->body_deadline:request->header_deadline); freak_http_due(server,request->idle_deadline); }
            break;
        }
        case FREAK_HTTP_CONN_WRITE:
            if(now>=conn->write_deadline || now>=conn->write_idle) freak_http_conn_destroy(conn);
            else { freak_http_due(server,conn->write_deadline); freak_http_due(server,conn->write_idle); }
            break;
        case FREAK_HTTP_CONN_DRAIN: if(now>=conn->drain_deadline) freak_http_conn_destroy(conn); else freak_http_due(server,conn->drain_deadline); break;
        default: break;
        }
    }
    if(!server->listener_armed && now>=server->accept_pause_until && server->conn_count+server->detached_queued<server->max_connections) freak_http_listener_arm(server,true);
    freak_http_supervise(server,now);
    /* A paused listener and worker supervision keep the old cadence. */
    if(!server->listener_armed || server->worker_index || server->workers>1) freak_http_due(server,now+FREAK_HTTP_SWEEP_MS);
}
/* End every hold: the held output goes out (or waits for the socket like
   any other output) and each connection's state machine moves on. */
static void freak_http_release_held(freak_http_server *server) {
    freak_http_conn *conn=server->held; server->held=NULL;
    while(conn) {
        freak_http_conn *next=conn->held_next; conn->held_next=NULL; conn->listed=false;
        if(!conn->dead) { conn->held=false; freak_http_service(conn); }
        conn=next;
    }
}
/* oni::poll is about to wait: nothing more will join a held batch soon. */
static void freak_http_poll_hook(void) {
    for(size_t i=0;i<freak_http_server_slots;i++) {
        freak_http_server *server=freak_http_servers[i];
        if(server->in_use && server->held) { freak_http_release_held(server); freak_http_bury(server); }
    }
}
/* One wait for readiness plus the resulting work. false: the poller failed. */
static bool freak_http_poll_once(freak_http_server *server,bool nowait) {
    /* Blocking (or polling only because the dispatch credit ran out): send
       what is held first. An oni server leaves that to the poll hook. */
    uint64_t now=freak_http_now_ms();
    /* A poll that only refreshes readiness while requests are still queued
       keeps the hold until the coarse clock has moved: each connection queues
       one request at a time, so releasing here would undo pipelined
       coalescing whenever more connections are busy than the dispatch credit.
       The next request of every held connection is already queued, and a
       handler that takes a tick or longer still gets its output out. */
    if(server->held && (!nowait || server->ready_head) && (!server->ready_head || now!=server->held_since_ms)) freak_http_release_held(server);
    int timeout=server->conn_count?FREAK_HTTP_SWEEP_MS:50;
    if(server->ready_head || server->hot || nowait) timeout=0;
#if defined(FREAK_HTTP_EPOLL)
    struct epoll_event events[FREAK_HTTP_EVENTS];
    uint64_t epoch=freak_oni_poll_epoch;
    int ready=epoll_wait(server->poller,events,FREAK_HTTP_EVENTS,timeout);
    if(ready<0 && errno!=EINTR) return false;
    server->last_ready=ready;
    server->drained=ready>=0 && ready<FREAK_HTTP_EVENTS; server->drained_epoch=epoch;
    for(int i=0;i<ready;i++) {
        freak_http_conn *conn=events[i].data.ptr;
        if(!conn) { freak_http_accept(server); continue; }
        if(conn->dead) continue;
        if(events[i].events&(EPOLLIN|EPOLLRDHUP|EPOLLHUP|EPOLLERR)) conn->readable=true;
        if(events[i].events&(EPOLLRDHUP|EPOLLHUP|EPOLLERR)) conn->peer_closed=true;
        if(events[i].events&(EPOLLOUT|EPOLLHUP|EPOLLERR)) conn->writable=true;
        freak_http_service(conn);
    }
#elif defined(FREAK_HTTP_KQUEUE)
    struct kevent events[FREAK_HTTP_EVENTS]; struct timespec wait={timeout/1000,(long)(timeout%1000)*1000000L};
    int ready=kevent(server->poller,NULL,0,events,FREAK_HTTP_EVENTS,&wait);
    if(ready<0 && errno!=EINTR) return false;
    for(int i=0;i<ready;i++) {
        freak_http_conn *conn=(freak_http_conn *)events[i].udata;
        if(!conn) { if(events[i].filter==EVFILT_READ) freak_http_accept(server); continue; }
        if(conn->dead) continue;
        if(events[i].filter==EVFILT_READ) conn->readable=true;
        if(events[i].filter==EVFILT_WRITE) conn->writable=true;
        if(events[i].flags&(EV_EOF|EV_ERROR)) { conn->readable=true; conn->writable=true; conn->peer_closed=true; }
    }
    for(int i=0;i<ready;i++) { freak_http_conn *conn=(freak_http_conn *)events[i].udata; if(conn && !conn->dead) freak_http_service(conn); }
#else
    /* Level-triggered (WSA)poll emulates the edges: ask only for readiness a
       connection is waiting on. */
    size_t capacity=server->conn_count+1;
#ifdef _WIN32
    WSAPOLLFD *descriptors=freak_http_allocate(capacity*sizeof(WSAPOLLFD));
#else
    struct pollfd *descriptors=freak_http_allocate(capacity*sizeof(struct pollfd));
#endif
    freak_http_conn **owners=freak_http_allocate(capacity*sizeof(freak_http_conn *)); size_t count=0;
    if(server->listener_armed) { descriptors[count].fd=server->listener; descriptors[count].events=FREAK_HTTP_POLL_IN; owners[count++]=NULL; }
    for(size_t i=0;i<server->conn_count;i++) {
        freak_http_conn *conn=server->conns[i]; short events=0;
        if((conn->state==FREAK_HTTP_CONN_READ || conn->state==FREAK_HTTP_CONN_DRAIN) && !conn->readable) events|=FREAK_HTTP_POLL_IN;
        if((conn->out_offset<conn->out_length || conn->file>=0) && !conn->writable) events|=FREAK_HTTP_POLL_OUT;
        if(!events) continue;
        descriptors[count].fd=conn->socket; descriptors[count].events=events; descriptors[count].revents=0; owners[count++]=conn;
    }
    int ready;
#ifdef _WIN32
    if(!count) { Sleep((DWORD)timeout); ready=0; }
    else ready=WSAPoll(descriptors,(ULONG)count,timeout);
    if(ready<0 && WSAGetLastError()!=WSAEINTR) { freak_http_free(descriptors); freak_http_free(owners); return false; }
#else
    ready=poll(descriptors,(nfds_t)count,timeout);
    if(ready<0 && errno!=EINTR) { freak_http_free(descriptors); freak_http_free(owners); return false; }
#endif
    for(size_t i=0;ready>0 && i<count;i++) {
        short revents=descriptors[i].revents; if(!revents) continue;
        freak_http_conn *conn=owners[i];
        if(!conn) { freak_http_accept(server); continue; }
        if(conn->dead) continue;
        if(revents&(FREAK_HTTP_POLL_IN|POLLHUP|POLLERR)) conn->readable=true;
        if(revents&(POLLHUP|POLLERR)) conn->peer_closed=true;
        if(revents&(FREAK_HTTP_POLL_OUT|POLLHUP|POLLERR)) conn->writable=true;
        freak_http_service(conn);
    }
    freak_http_free(descriptors); freak_http_free(owners);
#endif
    freak_http_conn *hot=server->hot; server->hot=NULL;
    while(hot) { freak_http_conn *conn=hot; hot=conn->hot_next; conn->hot=false; if(!conn->dead) freak_http_service(conn); }
    now=freak_http_now_ms();
    if(now>=server->next_sweep && now-server->last_sweep>=FREAK_HTTP_SWEEP_MS) { server->last_sweep=now; freak_http_sweep(server,now); }
    freak_http_bury(server);
    return true;
}
/* Inside an oni (hyakki), next_request parks the calling oni instead of
   blocking the thread, and any number of requests may be out at once: each
   can be answered from its own oni while this one accepts the next. */
static bool freak_http_oni_wait(freak_http_server *server,int64_t server_ticket) {
    if(server->ready_head || server->hot) return true;
#if defined(FREAK_HTTP_EPOLL) || defined(FREAK_HTTP_KQUEUE)
#if defined(FREAK_HTTP_EPOLL)
    if(server->last_ready>=FREAK_HTTP_EVENTS) return true; /* more may be pending */
#endif
    int64_t self=freak_oni_self(); freak_http_park_acceptor(server,self);
    (void)freak_oni_wait_socket((uint64_t)server->poller,false,server->conn_count?FREAK_HTTP_SWEEP_MS:50);
    /* the server may have been closed (and its slot reused) meanwhile */
    if(freak_http_find_server(server_ticket)==server) freak_http_unpark_acceptor(server,self);
#else
    /* WSAPoll has no single descriptor to park on: nap a tick and look again */
    freak_oni_sleep(1);
#endif
    /* checked after every wake: a cancel can land after a normal wake was queued */
    return !freak_oni_must_stop();
}
/* The acceptor oni was exorcised or its curfew passed while it waited:
   hand back a failed request instead of waiting again (an exorcised oni
   cannot park, so looping would spin). */
static int64_t freak_http_oni_cut_short(freak_http_server *server) {
    freak_http_request *failed=freak_http_new_request(server,NULL); int64_t ticket=freak_http_ticket_for(failed);
    if(freak_oni_cut_by_cancel()) freak_http_error(failed,503,"next_request was cut short: the oni waiting in it was exorcised");
    else freak_http_error(failed,408,"next_request was cut short: the oni waiting in it reached its curfew");
    return ticket;
}
/* The server was closed while its acceptor oni waited. Its slot may already
   hold a new server, so build the failure from the old ticket alone. */
static int64_t freak_http_oni_server_gone(int64_t server_ticket) {
    static freak_http_server gone; gone.ticket=server_ticket; /* zero limits: nothing is parsed */
    freak_http_request *failed=freak_http_new_request(&gone,NULL); int64_t ticket=freak_http_ticket_for(failed);
    freak_http_error(failed,503,"HTTP server closed while next_request waited"); return ticket;
}
int64_t freak_http_server_next_request(int64_t server_ticket) {
    freak_http_server *server=freak_http_require_server(server_ticket);
    bool oni=freak_oni_hooked();
    if(!oni && server->active) freak_http_fail("release the active request before accepting another");
    bool usable=!server->status && !freak_http_stopping(server);
    if(usable && !server->started && !freak_http_start(server)) { freak_http_request *failed=freak_http_new_request(server,NULL); int64_t ticket=freak_http_ticket_for(failed); if(!oni) server->active=ticket; freak_http_error(failed,500,"could not wait for HTTP connection"); return ticket; }
    /* Poll (without waiting when work is queued) between dispatches, so a
       pipelining client cannot keep other connections from being accepted,
       read, written or swept while its own requests keep the queue full.
       A blocking caller may spend any time on each request: it polls before
       every one. Inside an oni a dispatch only hands the request to another
       oni, so requests queued since the last poll go out on credit: at most
       FREAK_HTTP_DISPATCH_CREDIT of them before the next poll. */
    bool polled=false;
    for(;;) {
        if(server->status || freak_http_stopping(server)) {
            freak_http_request *failed=freak_http_new_request(server,NULL); int64_t ticket=freak_http_ticket_for(failed); if(!oni) server->active=ticket;
            freak_http_error(failed,503,server->status?"HTTP server is stopped or failed":"HTTP server stopped"); return ticket;
        }
        /* A blocking caller polls again as soon as the clock has moved since
           the last poll, so a slow handler still polls before every request;
           fast handlers drain what one epoll_wait found. */
        /* The rest of a connection's buffered batch costs a blocking caller no
           credit; the run bound and the clock check still make it poll. */
        if(server->ready_head && (polled || ((server->dispatch_credit>0 || (!oni && server->ready_head->pipelined)) && (oni || freak_http_now_ms()==server->polled_ms)))) {
            freak_http_request *request=server->ready_head; server->ready_head=request->ready_next; if(!server->ready_head) server->ready_tail=NULL;
            if(!request->conn && server->detached_queued) server->detached_queued--;
            if(request->abandoned) { freak_http_free_request(request); continue; }
            if(!polled && (oni || !request->pipelined)) server->dispatch_credit--;
            int64_t ticket=freak_http_ticket_for(request); if(!oni) server->active=ticket;
            if(request->conn) { request->conn->state=FREAK_HTTP_CONN_APP; request->socket=request->conn->socket; }
            return ticket;
        }
        if(oni && polled) {
            bool go_on=freak_http_oni_wait(server,server_ticket);
            if(freak_http_find_server(server_ticket)!=server) return freak_http_oni_server_gone(server_ticket);
            if(!go_on) return freak_http_oni_cut_short(server);
            polled=false; continue;
        }
        /* Credit spent with requests still queued: let the onis just handed
           requests run first, so under load only about a credit's worth of
           them (and their stacks) is alive at once. */
        if(oni && server->ready_head && !server->dispatch_credit) { server->dispatch_credit=-1; freak_oni_sleep(0); if(freak_http_find_server(server_ticket)!=server) return freak_http_oni_server_gone(server_ticket); continue; }
#if defined(FREAK_HTTP_EPOLL)
        /* Nothing queued, nothing to revisit, and no oni::poll since the
           poller was read to empty: any new readiness is still pending as
           the poller's own edge, which wakes the parked acceptor. */
        if(oni && !server->ready_head && !server->hot && server->drained && server->drained_epoch==freak_oni_poll_epoch) { polled=true; continue; }
#endif
        if(!freak_http_poll_once(server,oni)) {
            freak_http_request *failed=freak_http_new_request(server,NULL); int64_t ticket=freak_http_ticket_for(failed); if(!oni) server->active=ticket;
            freak_http_error(failed,500,"could not wait for HTTP connection"); return ticket;
        }
        server->dispatch_credit=FREAK_HTTP_DISPATCH_CREDIT; server->polled_ms=freak_http_now_ms(); polled=true;
    }
}

/* 1 when the client behind a request is gone: its connection was torn down,
   or the peer closed its side (a peeked read sees EOF or a hard error).
   Lets a handler skip expensive work nobody will read, like Go's request
   context or a dropped Rust future. Pipelined bytes count as still there. */
int64_t freak_http_server_request_gone(int64_t ticket) {
    freak_http_request *request=freak_http_require_request(ticket);
    freak_http_conn *conn=request->conn;
    if(!conn || conn->dead) return 1;
    unsigned char probe;
    for(;;) {
#ifdef _WIN32
        int got=recv(conn->socket,(char *)&probe,1,MSG_PEEK);
#else
        ssize_t got=recv(conn->socket,&probe,1,MSG_PEEK|MSG_DONTWAIT);
#endif
        if(got>0) return 0;
        if(got==0) return 1;
        if(freak_tcp_socket_error_is_interrupted()) continue;
        return freak_http_would_block()?0:1;
    }
}
int64_t freak_http_server_request_status(int64_t ticket) { return freak_http_require_request(ticket)->status; }
freak_word freak_http_server_request_error(int64_t ticket) { return freak_word_copy_cstr(freak_http_require_request(ticket)->error); }
static freak_http_request *freak_http_parsed(int64_t ticket) { freak_http_request *request=freak_http_require_request(ticket); if(!request->message_done || request->status) freak_http_fail("request metadata requires a successfully parsed request"); return request; }
/* A parsed request's method is an llhttp token and its target passed the
   visible-ASCII check in on_headers: both are valid UTF-8 already. */
/* GET, HEAD and an empty query are constants: no copy, nothing to release. */
freak_word freak_http_server_request_method(int64_t ticket) { freak_http_request *request=freak_http_parsed(ticket); if(request->method.length==3 && memcmp(request->method.data,"GET",3)==0) return freak_word_lit_sized("GET",3); if(request->method.length==4 && memcmp(request->method.data,"HEAD",4)==0) return freak_word_lit_sized("HEAD",4); return freak_http_ascii_word(request->method.data,request->method.length); }
freak_word freak_http_server_request_target(int64_t ticket) { freak_http_request *request=freak_http_parsed(ticket); return freak_http_ascii_word(request->target.data,request->target.length); }
freak_word freak_http_server_request_path(int64_t ticket) { freak_http_request *request=freak_http_parsed(ticket); const unsigned char *mark=request->target.length?memchr(request->target.data,'?',request->target.length):NULL; size_t end=mark?(size_t)(mark-request->target.data):request->target.length; return freak_http_ascii_word(request->target.data,end); }
freak_word freak_http_server_request_query(int64_t ticket) { freak_http_request *request=freak_http_parsed(ticket); const unsigned char *mark=request->target.length?memchr(request->target.data,'?',request->target.length):NULL; size_t begin=mark?(size_t)(mark-request->target.data)+1:request->target.length; if(begin==request->target.length) return freak_word_lit_sized("",0); return freak_http_ascii_word(request->target.data+begin,request->target.length-begin); }
freak_word freak_http_server_request_peer_ip(int64_t ticket) { freak_http_request *request=freak_http_parsed(ticket); return freak_http_word((const unsigned char *)request->peer_ip,strlen(request->peer_ip)); }
int64_t freak_http_server_request_peer_port(int64_t ticket) { freak_http_request *request=freak_http_parsed(ticket); return request->peer_port; }
int64_t freak_http_server_request_header_count(int64_t ticket) { return (int64_t)freak_http_parsed(ticket)->header_count; }
static freak_http_header *freak_http_header_at(int64_t ticket,int64_t index) { freak_http_request *request=freak_http_parsed(ticket); if(index<0 || (uint64_t)index>=request->header_count) freak_http_fail("request header index out of bounds"); return &request->headers[index]; }
freak_word freak_http_server_request_header_name(int64_t ticket,int64_t index) { freak_http_header *header=freak_http_header_at(ticket,index); return freak_http_word(header->name.data,header->name.length); }
freak_word freak_http_server_request_header_value(int64_t ticket,int64_t index) { freak_http_header *header=freak_http_header_at(ticket,index); return freak_http_word(header->value.data,header->value.length); }
int64_t freak_http_server_request_header_value_bytes(int64_t ticket,int64_t index) { freak_http_header *header=freak_http_header_at(ticket,index); return freak_http_bytes(header->value.data,header->value.length); }
int64_t freak_http_server_request_header_is_trailer(int64_t ticket,int64_t index) { return freak_http_header_at(ticket,index)->trailer?1:0; }
int64_t freak_http_server_request_header_find(int64_t ticket,freak_word name,int64_t start) {
    freak_http_request *request=freak_http_parsed(ticket); if(start<0 || name.length>request->limits.headers || (name.length&&!name.data)) freak_http_fail("invalid request header lookup");
    for(size_t i=(size_t)start;i<request->header_count;i++) { freak_http_text *candidate=&request->headers[i].name; if(candidate->length!=name.length) continue; bool match=true; for(size_t j=0;j<name.length;j++) if(candidate->data[j]!=freak_http_lower((unsigned char)name.data[j])) { match=false; break; } if(match) return (int64_t)i; } return -1;
}
int64_t freak_http_server_request_body(int64_t ticket) { freak_http_request *request=freak_http_parsed(ticket); if(!request->body) return freak_http_bytes(NULL,0); /* no body bytes arrived */ freak_byte_buffer_record *body=freak_byte_buffer_require(request->body,"HTTP body getter"); const unsigned char *data=body->data; size_t length=body->length; return freak_http_bytes(data,length); }
static bool freak_http_respondable(freak_http_request *request) { if(!request->message_done || request->status || request->responded || !request->conn) { snprintf(request->error,sizeof(request->error),"request cannot receive another response"); return false; } return true; }
int64_t freak_http_server_response_status(int64_t ticket,int64_t status) { freak_http_request *request=freak_http_require_request(ticket); if(!freak_http_respondable(request) || status<200 || status>599) { snprintf(request->error,sizeof(request->error),"response status must be 200 through 599"); return 0; } request->response_status=(int)status; return 1; }
static int64_t freak_http_add_response_header(freak_http_request *request,freak_word name,freak_word value);
int64_t freak_http_server_response_header(int64_t ticket,freak_word name,freak_word value) {
    freak_http_request *request=freak_http_require_request(ticket); if(!freak_http_respondable(request)) return 0;
    return freak_http_add_response_header(request,name,value);
}
static int64_t freak_http_add_response_header(freak_http_request *request,freak_word name,freak_word value) {
    if(!name.length || !name.data || name.length>127 || (value.length&&!value.data) || value.length>request->limits.headers) goto invalid;
    for(size_t i=0;i<name.length;i++) if(!freak_http_token((unsigned char)name.data[i])) goto invalid;
    if(!freak_http_field_value_ok((const unsigned char *)value.data,value.length)) goto invalid;
    static const struct { const char *name; size_t length; } blocked[]={{"content-length",14},{"transfer-encoding",17},{"connection",10},{"trailer",7},{"upgrade",7},{"keep-alive",10},{"proxy-connection",16}};
    for(size_t i=0;i<sizeof(blocked)/sizeof(*blocked);i++) if(blocked[i].length==name.length && freak_http_equal((const unsigned char *)name.data,name.length,blocked[i].name)) goto invalid;
    if(request->response_count>=request->limits.count || name.length+value.length+4>request->limits.headers-request->response_wire) goto invalid;
    if(request->response_count==request->response_capacity) { size_t capacity=request->response_capacity?request->response_capacity*2:16; if(capacity>request->limits.count) capacity=request->limits.count; request->response_headers=freak_http_grow_headers(request->response_headers,request->response_inline,request->response_count,capacity); request->response_capacity=capacity; }
    freak_http_header *header=&request->response_headers[request->response_count++];
    header->name=(freak_http_text){0}; header->value=(freak_http_text){0}; header->trailer=false;
    /* Both new fields are already bounded and validated above. If both fit
       without relocation, write the two consecutive spans in one reservation. */
    if(name.length+value.length<=request->arena_capacity-request->arena_length) {
        unsigned char *tail=request->arena+request->arena_length;
        memcpy(tail,name.data,name.length);
        if(value.length) memcpy(tail+name.length,value.data,value.length);
        header->name=(freak_http_text){tail,name.length};
        header->value=(freak_http_text){tail+name.length,value.length};
        request->arena_length+=name.length+value.length;
    } else {
        freak_http_field_append(request,&header->name,name.data,name.length,request->limits.headers);
        freak_http_field_append(request,&header->value,value.data,value.length,request->limits.headers);
    }
    request->response_wire+=name.length+value.length+4; return 1;
invalid:
    snprintf(request->error,sizeof(request->error),"invalid, framing-owned, or oversized response header"); return 0;
}
/* Queue the response and write what the socket takes now; the event loop
   finishes the rest while the application handles the next request.
   1 means the complete response was accepted for delivery. */
/* Queue the status line and headers, detach the request and put its
   connection in WRITE. *omit: the body must not be sent (HEAD, 204, 205, 304). */
static size_t freak_http_decimal(char *out,uint64_t value) {
    char digits[24]; size_t count=0;
    do { digits[count++]=(char)('0'+(int)(value%10)); value/=10; } while(value);
    for(size_t i=0;i<count;i++) out[i]=digits[count-1-i];
    return count;
}
static size_t freak_http_put(char *out,size_t at,const char *text,size_t length) { memcpy(out+at,text,length); return at+length; }
static freak_http_conn *freak_http_begin_response(freak_http_request *request,uint64_t length,const char *type,bool *omit_body,const unsigned char *inline_body,size_t inline_length) {
    freak_http_conn *conn=request->conn; freak_http_server *server=conn->server;
    bool keep=server->keep_alive_requests>0 && request->persistent && conn->served+1<server->keep_alive_requests && !freak_http_stopping(server);
    size_t limit=request->limits.headers+1024;
    /* The status line and framing headers are formatted by hand and the
       whole head goes straight into the connection's queue, which keeps its
       buffer between responses: no printf and no allocation per response. */
    char first[192]; size_t used=0;
    if(request->response_status==200 && keep) used=freak_http_put(first,used,"HTTP/1.1 200 OK\r\nConnection: keep-alive\r\nContent-Length: ",57);
    else {
        const char *reason=freak_http_reason(request->response_status);
        used=freak_http_put(first,used,"HTTP/1.1 ",9);
        used+=freak_http_decimal(first+used,(uint64_t)request->response_status);
        first[used++]=' ';
        used=freak_http_put(first,used,reason,strlen(reason));
        used=keep?freak_http_put(first,used,"\r\nConnection: keep-alive\r\n",26):freak_http_put(first,used,"\r\nConnection: close\r\n",21);
        if(request->response_status!=204) used=freak_http_put(first,used,"Content-Length: ",16);
    }
    if(request->response_status!=204) {
        used+=freak_http_decimal(first+used,request->response_status==205?0:length);
        used=freak_http_put(first,used,"\r\n",2);
    }
    bool content_type=false; size_t total=used+2;
    for(size_t i=0;i<request->response_count;i++) {
        freak_http_header *header=&request->response_headers[i]; if(freak_http_equal(header->name.data,header->name.length,"content-type")) content_type=true;
        total+=header->name.length+header->value.length+4;
    }
    size_t type_length=content_type?0:strlen(type);
    if(!content_type) total+=type_length+16;
    if(total>limit) freak_http_fail("internal bounded text admission failed");
    bool omit=request->response_status==204 || request->response_status==205 || request->response_status==304 || (request->method.length==4 && freak_http_equal(request->method.data,4,"head"));
    if(omit) inline_length=0;
    char *head=(char *)freak_http_queue_reserve(&conn->out,&conn->out_length,&conn->out_offset,total+inline_length); size_t at=0;
    at=freak_http_put(head,at,first,used);
    for(size_t i=0;i<request->response_count;i++) {
        freak_http_header *header=&request->response_headers[i];
        at=freak_http_put(head,at,(const char *)header->name.data,header->name.length); at=freak_http_put(head,at,": ",2);
        at=freak_http_put(head,at,(const char *)header->value.data,header->value.length); at=freak_http_put(head,at,"\r\n",2);
    }
    if(!content_type) { at=freak_http_put(head,at,"Content-Type: ",14); at=freak_http_put(head,at,type,type_length); at=freak_http_put(head,at,"\r\n",2); }
    at=freak_http_put(head,at,"\r\n",2);
    if(at!=total) freak_http_fail("internal response head size mismatch");
    if(inline_length) memcpy(head+total,inline_body,inline_length);
    conn->out_length+=total+inline_length;
    *omit_body=omit;
    request->responded=true; conn->request=NULL; request->conn=NULL; request->socket=FREAK_INVALID_NATIVE_SOCKET;
    uint64_t now=freak_http_now_ms();
    /* A persistent client may have pipelined more requests: closing with them
       unread can reset the connection before the last response is read. */
    conn->state=FREAK_HTTP_CONN_WRITE; conn->close_after_write=!keep; conn->drain_after_write=!keep && request->persistent;
    conn->write_deadline=now+request->limits.body_ms; conn->write_idle=now+request->limits.idle_ms;
    freak_http_due(server,conn->write_deadline<conn->write_idle?conn->write_deadline:conn->write_idle);
    return conn;
}
static int64_t freak_http_send(freak_http_request *request,const unsigned char *body,size_t length,const char *type) {
    if(!freak_http_respondable(request)) return 0;
    if(request->response_status!=205 && length>request->limits.body) { snprintf(request->error,sizeof(request->error),"response body exceeds configured limit"); return 0; }
    freak_http_conn *conn=request->conn;
    /* Pipelined input behind this request means the response is likely held:
       it stays in the connection's own queue then. */
    unsigned char *own=NULL; bool borrowed=conn->out_offset==conn->out_length && conn->in_offset==conn->in_length;
    if(borrowed) {
        if(!freak_http_shared_out) freak_http_shared_out=freak_http_allocate(65536);
        if(conn->out) { freak_http_free(conn->out); conn->out=NULL; } /* empty: give it back */
        conn->out=freak_http_shared_out; conn->out_length=conn->out_offset=0;
    }
    bool omit=false; freak_http_begin_response(request,length,type,&omit,body,length<=16384?length:0); freak_http_server *server=conn->server;
    if(omit) length=0;
    /* Small bodies travel in the header's segment; large ones are written in
       place and only their unsent tail is copied. */
    bool failed=false;
    if(length<=16384) {
        /* More requests already wait in this connection's input: hold the
           response so their responses leave with it in one write. The hold
           ends when the input runs dry, at the next oni::poll or poll, or
           once 64 KiB are waiting. */
        conn->held=!conn->close_after_write && conn->in_offset<conn->in_length && conn->out_length-conn->out_offset<=65536;
        if(conn->held) { if(!conn->listed) { if(!server->held) server->held_since_ms=freak_http_now_ms(); conn->listed=true; conn->held_next=server->held; server->held=conn; } }
        else failed=!freak_http_flush(conn);
    }
    else {
        conn->held=false; failed=!freak_http_flush(conn);
        size_t offset=0;
        while(!failed && conn->out_offset==conn->out_length && conn->writable && offset<length) {
            long sent=freak_http_send_some(conn->socket,body+offset,length-offset);
            if(sent<0) failed=true; else if(sent==0) conn->writable=false; else offset+=(size_t)sent;
        }
        if(!failed && offset<length) freak_http_queue_out(conn,body+offset,length-offset);
    }
    if(borrowed) {
        /* Return the lent buffer; what the socket did not take moves to the
           connection's own queue. A grow or trim replaced the lent buffer. */
        unsigned char *used=conn->out; size_t from=conn->out_offset,left=conn->out_length-conn->out_offset;
        conn->out=own; conn->out_length=conn->out_offset=0;
        if(left) freak_http_queue_append(&conn->out,&conn->out_length,&conn->out_offset,used+from,left);
        if(used!=freak_http_shared_out) { freak_http_shared_out=NULL; freak_http_free(used); }
    }
    if(failed) { freak_http_conn_destroy(conn); freak_http_bury(server); snprintf(request->error,sizeof(request->error),"could not send complete HTTP response"); return 0; }
    freak_http_service(conn); freak_http_bury(server);
    return 1;
}
int64_t freak_http_server_send_bytes(int64_t ticket,int64_t body_ticket) { freak_http_request *request=freak_http_require_request(ticket); freak_byte_buffer_record *body=freak_byte_buffer_require(body_ticket,"HTTP response body"); if(body->status!=FREAK_BYTE_BUFFER_OK) { snprintf(request->error,sizeof(request->error),"response ByteBuffer has a pending error"); return 0; } return freak_http_send(request,body->data,body->length,"application/octet-stream"); }
int64_t freak_http_server_send_text(int64_t ticket,freak_word body) { freak_http_request *request=freak_http_require_request(ticket); if(!freak_byte_buffer_utf8_valid((const uint8_t *)body.data,body.length)) { snprintf(request->error,sizeof(request->error),"text response requires NUL-free UTF-8"); return 0; } return freak_http_send(request,(const unsigned char *)body.data,body.length,"text/plain; charset=utf-8"); }
/* Open a regular file read-only for a streamed response; -1 on failure. */
static int freak_http_open_response_file(freak_word path,uint64_t *size,int64_t *modified,int64_t *modified_ns,const char **problem) {
    if(!path.data || !path.length || memchr(path.data,'\0',path.length)) { *problem="response file path is empty or contains NUL"; return -1; }
    char *name=malloc(path.length+1); if(!name) { *problem="response file path allocation failed"; return -1; }
    memcpy(name,path.data,path.length); name[path.length]='\0';
    int descriptor=-1;
#ifdef _WIN32
    int wide_count=MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,name,-1,NULL,0);
    wchar_t *wide_name=wide_count?malloc((size_t)wide_count*sizeof(*wide_name)):NULL;
    if(wide_name && MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,name,-1,wide_name,wide_count)) {
        wide_name=freak_fs_windows_filename(wide_name);
        if(wide_name) descriptor=_wopen(wide_name,_O_RDONLY|_O_BINARY|_O_NOINHERIT);
    }
    free(wide_name); free(name);
    struct _stat64 metadata;
    if(descriptor>=0 && (_fstat64(descriptor,&metadata)!=0 || !(metadata.st_mode&_S_IFREG))) { _close(descriptor); *problem="response file is not a regular file"; return -1; }
#else
    /* Nonblocking open refuses to wait on a FIFO; regular files ignore it. */
    descriptor=open(name,O_RDONLY|O_NONBLOCK|O_CLOEXEC); free(name);
    struct stat metadata;
    if(descriptor>=0 && (fstat(descriptor,&metadata)!=0 || !S_ISREG(metadata.st_mode))) { close(descriptor); *problem="response file is not a regular file"; return -1; }
#endif
    if(descriptor<0) { *problem="cannot open response file"; return -1; }
    *size=(uint64_t)metadata.st_size; *modified=(int64_t)metadata.st_mtime;
#ifdef _WIN32
    /* NTFS keeps the write time in 100 ns units. */
    BY_HANDLE_FILE_INFORMATION information;
    HANDLE handle=(HANDLE)_get_osfhandle(descriptor);
    *modified_ns=handle!=INVALID_HANDLE_VALUE && GetFileInformationByHandle(handle,&information)?(int64_t)(((((uint64_t)information.ftLastWriteTime.dwHighDateTime)<<32)|information.ftLastWriteTime.dwLowDateTime)%10000000u)*100:0;
#elif defined(__APPLE__)
    *modified_ns=(int64_t)metadata.st_mtimespec.tv_nsec;
#else
    *modified_ns=(int64_t)metadata.st_mtim.tv_nsec;
#endif
    return descriptor;
}
/* ── Validators and ranges for file responses (RFC 9110 §8.8, §13, §14) ─ */
/* Days since 1970-01-01 for a proleptic Gregorian date, and back. */
static int64_t freak_http_days_from_civil(int64_t year,unsigned month,unsigned day) {
    year-=month<=2; int64_t era=(year>=0?year:year-399)/400; unsigned yoe=(unsigned)(year-era*400);
    unsigned doy=(153*(month+(month>2?-3:9))+2)/5+day-1; unsigned doe=yoe*365+yoe/4-yoe/100+doy;
    return era*146097+(int64_t)doe-719468;
}
static const char *const freak_http_months[12]={"Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"};
/* IMF-fixdate, e.g. "Sun, 06 Nov 1994 08:49:37 GMT" (29 bytes + NUL). */
static void freak_http_format_date(int64_t seconds,char text[32]) {
    static const char *const weekdays[7]={"Thu","Fri","Sat","Sun","Mon","Tue","Wed"};
    int64_t days=seconds>=0?seconds/86400:-((-seconds+86399)/86400); int64_t rest=seconds-days*86400;
    int64_t z=days+719468; int64_t era=(z>=0?z:z-146096)/146097; unsigned doe=(unsigned)(z-era*146097);
    unsigned yoe=(doe-doe/1460+doe/36524-doe/146096)/365; int64_t year=(int64_t)yoe+era*400;
    unsigned doy=doe-(365*yoe+yoe/4-yoe/100); unsigned mp=(5*doy+2)/153; unsigned day=doy-(153*mp+2)/5+1;
    unsigned month=mp<10?mp+3:mp-9; year+=month<=2;
    snprintf(text,32,"%s, %02u %s %04lld %02u:%02u:%02u GMT",weekdays[((days%7)+7)%7],day,freak_http_months[month-1],(long long)year,
        (unsigned)(rest/3600),(unsigned)(rest/60%60),(unsigned)(rest%60));
}
static bool freak_http_read_number(const unsigned char **at,const unsigned char *end,unsigned min_digits,unsigned max_digits,unsigned *value) {
    unsigned digits=0,result=0; while(*at<end && **at>='0' && **at<='9' && digits<max_digits) { result=result*10+(unsigned)(**at-'0'); (*at)++; digits++; }
    *value=result; return digits>=min_digits;
}
static bool freak_http_read_month(const unsigned char **at,const unsigned char *end,unsigned *month) {
    if(end-*at<3) return false;
    for(unsigned i=0;i<12;i++) if(freak_http_lower((*at)[0])==freak_http_lower((unsigned char)freak_http_months[i][0]) && freak_http_lower((*at)[1])==(unsigned char)freak_http_months[i][1] && freak_http_lower((*at)[2])==(unsigned char)freak_http_months[i][2]) { *month=i+1; *at+=3; return true; }
    return false;
}
static bool freak_http_read_clock(const unsigned char **at,const unsigned char *end,unsigned *hour,unsigned *minute,unsigned *second) {
    if(!freak_http_read_number(at,end,2,2,hour) || *at>=end || **at!=':') return false; (*at)++;
    if(!freak_http_read_number(at,end,2,2,minute) || *at>=end || **at!=':') return false; (*at)++;
    return freak_http_read_number(at,end,2,2,second) && *hour<24 && *minute<60 && *second<61;
}
/* An HTTP-date in any of the three forms recipients must accept: IMF-fixdate,
   RFC 850 ("Sunday, 06-Nov-94 08:49:37 GMT") and asctime
   ("Sun Nov  6 08:49:37 1994"). false: not a date (the header is ignored). */
static bool freak_http_parse_date(const unsigned char *at,size_t length,int64_t *seconds) {
    const unsigned char *end=at+length; unsigned day=0,month=0,year=0,hour=0,minute=0,second=0;
    while(at<end && (*at==' ' || *at=='\t')) at++;
    while(end>at && (end[-1]==' ' || end[-1]=='\t')) end--;
    const unsigned char *name=at; while(at<end && ((*at>='a'&&*at<='z')||(*at>='A'&&*at<='Z'))) at++;
    if(at-name<3) return false;
    if(at<end && *at==',') {
        at++; while(at<end && *at==' ') at++;
        if(!freak_http_read_number(&at,end,2,2,&day) || at>=end || (*at!=' ' && *at!='-')) return false;
        unsigned char separator=*at++; if(!freak_http_read_month(&at,end,&month) || at>=end || *at++!=separator) return false;
        if(separator==' ') { if(!freak_http_read_number(&at,end,4,4,&year)) return false; }
        else { if(!freak_http_read_number(&at,end,2,2,&year)) return false; year+=year<70?2000:1900; }
        if(at>=end || *at++!=' ' || !freak_http_read_clock(&at,end,&hour,&minute,&second)) return false;
        if(end-at!=4 || memcmp(at," GMT",4)!=0) return false;
    } else {
        if(at>=end || *at++!=' ' || !freak_http_read_month(&at,end,&month) || at>=end || *at++!=' ') return false;
        if(at<end && *at==' ') at++;
        if(!freak_http_read_number(&at,end,1,2,&day) || at>=end || *at++!=' ' || !freak_http_read_clock(&at,end,&hour,&minute,&second)) return false;
        if(at>=end || *at++!=' ' || !freak_http_read_number(&at,end,4,4,&year) || at!=end) return false;
    }
    if(day<1 || day>31) return false;
    *seconds=freak_http_days_from_civil((int64_t)year,month,day)*86400+(int64_t)hour*3600+(int64_t)minute*60+(int64_t)second;
    return true;
}
/* First request header with this lowercase name, or NULL. */
static const freak_http_text *freak_http_request_field(const freak_http_request *request,const char *name) {
    for(size_t i=0;i<request->header_count;i++) if(!request->headers[i].trailer && freak_http_equal(request->headers[i].name.data,request->headers[i].name.length,name)) return &request->headers[i].value;
    return NULL;
}
static const freak_http_text *freak_http_response_field(const freak_http_request *request,const char *name) {
    for(size_t i=0;i<request->response_count;i++) if(freak_http_equal(request->response_headers[i].name.data,request->response_headers[i].name.length,name)) return &request->response_headers[i].value;
    return NULL;
}
/* Does an If-None-Match / If-Range list name this entity tag? weak: compare
   ignoring W/ (If-None-Match); strong: a weak tag on either side never
   matches (If-Range). */
static bool freak_http_tag_matches(const freak_http_text *field,const unsigned char *tag,size_t tag_length,bool weak) {
    bool tag_weak=tag_length>=2 && tag[0]=='W' && tag[1]=='/'; if(tag_weak) { tag+=2; tag_length-=2; }
    if(tag_length<2 || tag[0]!='"' || tag[tag_length-1]!='"' || (tag_weak && !weak)) return false;
    const unsigned char *at=field->data,*end=field->data+field->length;
    for(;;) {
        while(at<end && (*at==' ' || *at=='\t' || *at==',')) at++;
        if(at>=end) return false;
        if(*at=='*') return weak;
        bool candidate_weak=false; if(end-at>=2 && at[0]=='W' && at[1]=='/') { candidate_weak=true; at+=2; }
        if(at>=end || *at!='"') return false;
        const unsigned char *close=memchr(at+1,'"',(size_t)(end-at-1)); if(!close) return false;
        size_t length=(size_t)(close-at+1);
        if((weak || !candidate_weak) && length==tag_length && memcmp(at,tag,length)==0) return true;
        at=close+1;
    }
}
/* Parse one "bytes=first-last" / "first-" / "-suffix" range against size.
   1: satisfiable (*start, *count); 0: ignore the header and send it all
   (other unit, several ranges, bad syntax); -1: unsatisfiable (416). */
static int freak_http_parse_range(const freak_http_text *field,uint64_t size,uint64_t *start,uint64_t *count) {
    const unsigned char *at=field->data,*end=field->data+field->length;
    while(at<end && (*at==' ' || *at=='\t')) at++;
    while(end>at && (end[-1]==' ' || end[-1]=='\t')) end--;
    if(end-at<6 || !freak_http_equal(at,5,"bytes") || at[5]!='=') return 0;
    at+=6; while(at<end && (*at==' ' || *at=='\t')) at++;
    while(end>at && (end[-1]==',' || end[-1]==' ' || end[-1]=='\t')) end--;
    if(memchr(at,',',(size_t)(end-at))) return 0;
    uint64_t first=0,last=0; bool has_first=false,has_last=false; unsigned digits=0;
    while(at<end && *at>='0' && *at<='9') { if(++digits>18) return 0; first=first*10+(uint64_t)(*at-'0'); at++; has_first=true; }
    while(at<end && (*at==' ' || *at=='\t')) at++;
    if(at>=end || *at++!='-') return 0;
    while(at<end && (*at==' ' || *at=='\t')) at++;
    digits=0; while(at<end && *at>='0' && *at<='9') { if(++digits>18) return 0; last=last*10+(uint64_t)(*at-'0'); at++; has_last=true; }
    if(at!=end || (!has_first && !has_last)) return 0;
    if(!has_first) { if(!last || !size) return -1; *start=last>=size?0:size-last; *count=size-*start; return 1; }
    if(has_last && last<first) return 0;
    if(first>=size) return -1;
    if(!has_last || last>=size) last=size-1;
    *start=first; *count=last-first+1; return 1;
}
static bool freak_http_add_text_header(freak_http_request *request,const char *name,const char *value) {
    freak_word name_word={name,strlen(name),strlen(name),false},value_word={value,strlen(value),strlen(value),false};
    return freak_http_add_response_header(request,name_word,value_word)==1;
}
/* Decide the status of a file response: 200 (whole file), 206 (*start,
   *count), 304 or 416. Adds ETag, Last-Modified and Accept-Ranges unless the
   application set its own validators, which are then the ones compared. Only
   a plain 200 is negotiated: a status the application chose is sent as is.
   modified_ns is the sub-second part of the modification time: it keeps the
   ETag of a same-length rewrite within one second distinct. Every header
   insertion can grow (move) the response header array, so field pointers are
   looked up again after the last insertion, and a response falls back to the
   whole file when its Content-Range does not fit the header budget. */
static void freak_http_negotiate_file(freak_http_request *request,uint64_t size,int64_t modified,int64_t modified_ns,uint64_t *start,uint64_t *count) {
    *start=0; *count=size;
    if(request->response_status!=200) return;
    bool get=freak_http_equal(request->method.data,request->method.length,"get");
    bool head=freak_http_equal(request->method.data,request->method.length,"head");
    char text[64];
    if(!freak_http_response_field(request,"etag")) {
        snprintf(text,sizeof(text),"\"%llx.%llx-%llx\"",(unsigned long long)modified,(unsigned long long)modified_ns,(unsigned long long)size);
        freak_http_add_text_header(request,"ETag",text);
    }
    if(!freak_http_response_field(request,"last-modified")) { freak_http_format_date(modified,text); freak_http_add_text_header(request,"Last-Modified",text); }
    if(!freak_http_response_field(request,"accept-ranges")) freak_http_add_text_header(request,"Accept-Ranges","bytes");
    if(!get && !head) return;
    /* No more insertions until the validators have been compared. A
       validator that did not fit is simply not compared. */
    const freak_http_text *tag=freak_http_response_field(request,"etag");
    const freak_http_text *date=freak_http_response_field(request,"last-modified");
    bool dated=date && freak_http_parse_date(date->data,date->length,&modified);
    /* §13.2.2: If-None-Match wins over If-Modified-Since. */
    const freak_http_text *none_match=freak_http_request_field(request,"if-none-match");
    if(none_match) { if(tag && freak_http_tag_matches(none_match,tag->data,tag->length,true)) { request->response_status=304; return; } }
    else {
        const freak_http_text *since=freak_http_request_field(request,"if-modified-since"); int64_t when=0;
        if(since && dated && freak_http_parse_date(since->data,since->length,&when) && modified<=when) { request->response_status=304; return; }
    }
    const freak_http_text *range=get?freak_http_request_field(request,"range"):NULL;
    if(!range) return;
    const freak_http_text *if_range=freak_http_request_field(request,"if-range");
    if(if_range) {
        const unsigned char *value=if_range->data; size_t length=if_range->length;
        while(length && (*value==' ' || *value=='\t')) { value++; length--; }
        bool current;
        if(length && (*value=='"' || (length>=2 && value[0]=='W' && value[1]=='/'))) current=tag && freak_http_tag_matches(if_range,tag->data,tag->length,false);
        /* A date is never taken as strong: two writes within one second
           share it, and nothing says the client saw it after the second
           ended, so a resume could splice two versions together. Every
           file response carries an ETag, which is the validator to resume
           with. Sending the whole file is always allowed (§13.1.5). */
        else current=false;
        if(!current) return;
    }
    uint64_t first=0,length=0;
    int parsed=freak_http_parse_range(range,size,&first,&length);
    if(parsed==0) return;
    if(parsed<0) snprintf(text,sizeof(text),"bytes */%llu",(unsigned long long)size);
    else snprintf(text,sizeof(text),"bytes %llu-%llu/%llu",(unsigned long long)first,(unsigned long long)(first+length-1),(unsigned long long)size);
    if(!freak_http_add_text_header(request,"Content-Range",text)) return; /* no room: send it all */
    if(parsed<0) { request->response_status=416; *count=0; }
    else { request->response_status=206; *start=first; *count=length; }
}
/* Stream a file as the response body, at any size: nothing is buffered
   beyond one chunk. On failure (missing file, directory) the request stays
   unanswered, so the application can still send an error. */
int64_t freak_http_server_send_file(int64_t ticket,freak_word path) {
    freak_http_request *request=freak_http_require_request(ticket);
    if(!freak_http_respondable(request)) return 0;
    const char *problem=NULL; uint64_t size=0,start=0,count=0; int64_t modified=0,modified_ns=0;
    int file=freak_http_open_response_file(path,&size,&modified,&modified_ns,&problem);
    if(file<0) { snprintf(request->error,sizeof(request->error),"%s",problem); return 0; }
    size_t own_headers=request->response_count,own_wire=request->response_wire;
    freak_http_negotiate_file(request,size,modified,modified_ns,&start,&count);
#ifdef _WIN32
    /* The chunked pump reads sequentially from the current position. On
       failure the request is left as the application had it. */
    if(start && _lseeki64(file,(__int64)start,SEEK_SET)!=(__int64)start) {
        _close(file);
        for(size_t i=own_headers;i<request->response_count;i++) { freak_http_free(request->response_headers[i].name.data); freak_http_free(request->response_headers[i].value.data); memset(&request->response_headers[i],0,sizeof(request->response_headers[i])); }
        request->response_count=own_headers; request->response_wire=own_wire; request->response_status=200;
        snprintf(request->error,sizeof(request->error),"cannot seek response file"); return 0;
    }
#else
    (void)own_headers; (void)own_wire;
#endif
    bool omit=false; freak_http_conn *conn=freak_http_begin_response(request,count,"application/octet-stream",&omit,NULL,0); freak_http_server *server=conn->server;
    if(omit || !count) {
#ifdef _WIN32
        _close(file);
#else
        close(file);
#endif
    } else {
        /* A large download may take as long as it keeps making progress:
           only the idle gap between writes is bounded. */
        conn->file=file; conn->file_offset=start; conn->file_remaining=count; conn->write_deadline=UINT64_MAX;
    }
    conn->held=false;
    if(!freak_http_flush(conn)) { freak_http_conn_destroy(conn); freak_http_bury(server); snprintf(request->error,sizeof(request->error),"could not send complete HTTP response"); return 0; }
    freak_http_service(conn); freak_http_bury(server);
    return 1;
}
void freak_http_server_request_release(int64_t ticket) {
    freak_http_request *request=freak_http_require_request(ticket);
    freak_http_server *server=freak_http_find_server(request->server);
    if(server && server->active==ticket) server->active=0;
    /* Released without a response: the connection cannot be reused. */
    if(request->conn) {
        freak_http_conn *conn=request->conn; conn->request=NULL; request->conn=NULL;
        /* Responses held for this one still go out, as far as the socket takes them now. */
        if(conn->held) { conn->held=false; if(conn->writable) (void)freak_http_flush(conn); }
        freak_http_conn_destroy(conn); if(server) freak_http_bury(server);
    }
    freak_http_free_request(request);
}
int64_t freak_http_server_live_servers(void) { return (int64_t)freak_http_server_live; }
int64_t freak_http_server_live_requests(void) { return (int64_t)freak_http_request_live; }
int64_t freak_http_server_live_sockets(void) { return (int64_t)freak_http_socket_live; }
int64_t freak_http_server_live_connections(void) { return (int64_t)freak_http_connection_live; }
int64_t freak_http_server_retained_bytes(void) {
    uint64_t bytes=freak_http_owned_bytes;
    for(size_t i=0;i<freak_http_request_slots;i++) if(freak_http_requests[i].request && freak_http_requests[i].request->body) bytes+=freak_byte_buffer_require(freak_http_requests[i].request->body,"HTTP retained-byte count")->capacity;
    /* Requests still being parsed or waiting in the ready queue have no ticket
       yet but already own body storage. A queued request is counted once, from
       the queue, even while its connection still points at it. */
    for(size_t i=0;i<freak_http_server_slots;i++) {
        freak_http_server *server=freak_http_servers[i]; if(!server->in_use) continue;
        for(freak_http_request *request=server->ready_head;request;request=request->ready_next)
            if(!request->slot && request->body) bytes+=freak_byte_buffer_require(request->body,"HTTP retained-byte count")->capacity;
        for(size_t c=0;c<server->conn_count;c++) {
            freak_http_conn *conn=server->conns[c]; freak_http_request *request=conn->request;
            if(request && !request->slot && conn->state!=FREAK_HTTP_CONN_QUEUED && request->body) bytes+=freak_byte_buffer_require(request->body,"HTTP retained-byte count")->capacity;
        }
    }
    if(bytes>INT64_MAX) freak_http_fail("retained-byte counter overflow"); return (int64_t)bytes;
}

/* Scalar LLVM adapters share every parser/socket/owner path above. */
int64_t freak_llvm_http_server_open(int64_t port) { return freak_http_server_open(port); }
int64_t freak_llvm_http_server_bind(int64_t address, int64_t port, int64_t allow_non_loopback) { return freak_http_server_bind(freak_llvm_word_view(address), port, allow_non_loopback); }
int64_t freak_llvm_http_server_status(int64_t server) { return freak_http_server_status(server); }
int64_t freak_llvm_http_server_error(int64_t server) { return freak_llvm_word_take(freak_http_server_error(server)); }
int64_t freak_llvm_http_server_local_port(int64_t server) { return freak_http_server_local_port(server); }
void freak_llvm_http_server_set_limits(int64_t server, int64_t line_bytes, int64_t header_bytes, int64_t header_count, int64_t body_bytes) { freak_http_server_set_limits(server, line_bytes, header_bytes, header_count, body_bytes); }
void freak_llvm_http_server_set_timeouts(int64_t server, int64_t header_ms, int64_t body_ms, int64_t idle_ms) { freak_http_server_set_timeouts(server, header_ms, body_ms, idle_ms); }
void freak_llvm_http_server_set_chunk_limits(int64_t server, int64_t chunk_metadata_bytes, int64_t trailer_bytes) { freak_http_server_set_chunk_limits(server, chunk_metadata_bytes, trailer_bytes); }
void freak_llvm_http_server_set_keep_alive(int64_t server, int64_t idle_ms, int64_t max_requests) { freak_http_server_set_keep_alive(server, idle_ms, max_requests); }
void freak_llvm_http_server_set_max_connections(int64_t server, int64_t count) { freak_http_server_set_max_connections(server, count); }
void freak_llvm_http_server_set_workers(int64_t server, int64_t count) { freak_http_server_set_workers(server, count); }
int64_t freak_llvm_http_server_worker_index(int64_t server) { return freak_http_server_worker_index(server); }
void freak_llvm_http_server_stop(int64_t server) { freak_http_server_stop(server); }
void freak_llvm_http_server_close(int64_t server) { freak_http_server_close(server); }
int64_t freak_llvm_http_server_next_request(int64_t server) { return freak_http_server_next_request(server); }
int64_t freak_llvm_http_server_request_status(int64_t request) { return freak_http_server_request_status(request); }
int64_t freak_llvm_http_server_request_error(int64_t request) { return freak_llvm_word_take(freak_http_server_request_error(request)); }
/* Compiled programs get the registry record and the bytes in one step (short
   fields use the inline record) instead of a C word that is then adopted.
   Each result is still an independent owner. */
static int64_t freak_http_llvm_word(const unsigned char *bytes,size_t length) {
    bool untracked;
    freak_llvm_owned_word *owned=freak_llvm_word_record_alloc(length,&untracked);
    if(!owned) freak_http_fail("out of memory");
    if(length) memcpy(owned->pointer,bytes,length);
    ((char *)owned->pointer)[length]=0;
    return (int64_t)(uintptr_t)owned->pointer;
}
static size_t freak_http_path_end(const freak_http_request *request) {
    const unsigned char *mark=request->target.length?memchr(request->target.data,'?',request->target.length):NULL;
    return mark?(size_t)(mark-request->target.data):request->target.length;
}
int64_t freak_llvm_http_server_request_method(int64_t ticket) {
    freak_http_request *request=freak_http_parsed(ticket); const unsigned char *m=request->method.data; size_t n=request->method.length;
    /* Already resolved and validated this request. Return the same static
       literals as the C adapter without another ticket-table lookup. */
    if(n==3 && memcmp(m,"GET",3)==0) return (int64_t)(uintptr_t)"GET";
    if(n==4 && memcmp(m,"HEAD",4)==0) return (int64_t)(uintptr_t)"HEAD";
    return freak_http_llvm_word(m,n);
}
int64_t freak_llvm_http_server_request_peer_ip(int64_t request) { return freak_llvm_word_take(freak_http_server_request_peer_ip(request)); }
int64_t freak_llvm_http_server_request_peer_port(int64_t request) { return freak_http_server_request_peer_port(request); }
int64_t freak_llvm_http_server_request_target(int64_t ticket) { freak_http_request *request=freak_http_parsed(ticket); return freak_http_llvm_word(request->target.data,request->target.length); }
int64_t freak_llvm_http_server_request_path(int64_t ticket) { freak_http_request *request=freak_http_parsed(ticket); return freak_http_llvm_word(request->target.data,freak_http_path_end(request)); }
int64_t freak_llvm_http_server_request_query(int64_t ticket) { freak_http_request *request=freak_http_parsed(ticket); size_t end=freak_http_path_end(request); if(end+1>=request->target.length) return freak_llvm_word_take(freak_word_lit_sized("",0)); return freak_http_llvm_word(request->target.data+end+1,request->target.length-end-1); }
int64_t freak_llvm_http_server_request_header_count(int64_t request) { return freak_http_server_request_header_count(request); }
int64_t freak_llvm_http_server_request_header_name(int64_t request, int64_t index) { freak_http_header *header=freak_http_header_at(request,index); return freak_http_llvm_word(header->name.data,header->name.length); }
int64_t freak_llvm_http_server_request_header_value(int64_t request, int64_t index) { return freak_llvm_word_take(freak_http_server_request_header_value(request, index)); }
int64_t freak_llvm_http_server_request_header_value_bytes(int64_t request, int64_t index) { return freak_http_server_request_header_value_bytes(request, index); }
int64_t freak_llvm_http_server_request_header_is_trailer(int64_t request, int64_t index) { return freak_http_server_request_header_is_trailer(request, index); }
int64_t freak_llvm_http_server_request_header_find(int64_t request, int64_t name, int64_t start) { return freak_http_server_request_header_find(request, freak_llvm_word_view(name), start); }
int64_t freak_llvm_http_server_request_body(int64_t request) { return freak_http_server_request_body(request); }
int64_t freak_llvm_http_server_response_status(int64_t request, int64_t status) { return freak_http_server_response_status(request, status); }
int64_t freak_llvm_http_server_response_header(int64_t request, int64_t name, int64_t value) { return freak_http_server_response_header(request, freak_llvm_word_view(name), freak_llvm_word_view(value)); }
int64_t freak_llvm_http_server_send_bytes(int64_t request, int64_t body) { return freak_http_server_send_bytes(request, body); }
int64_t freak_llvm_http_server_send_file(int64_t request, int64_t path) { return freak_http_server_send_file(request, freak_llvm_word_view(path)); }
int64_t freak_llvm_http_server_send_text(int64_t request, int64_t body) { return freak_http_server_send_text(request, freak_llvm_word_view(body)); }
void freak_llvm_http_server_request_release(int64_t request) { freak_http_server_request_release(request); }
int64_t freak_llvm_http_server_live_servers(void) { return freak_http_server_live_servers(); }
int64_t freak_llvm_http_server_live_requests(void) { return freak_http_server_live_requests(); }
int64_t freak_llvm_http_server_live_sockets(void) { return freak_http_server_live_sockets(); }
int64_t freak_llvm_http_server_retained_bytes(void) { return freak_http_server_retained_bytes(); }

#endif
