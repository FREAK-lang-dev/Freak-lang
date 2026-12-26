#pragma once

#include <stdint.h>

/* Compiler-private V4 system ABI, using the live owned word handles supplied
   by freak_v4_word_runtime. It is not a foreign ABI for FREAK word/results.

   Setup snapshots argv before source main. Count includes the program at 0.
   Each arg call returns an independent owner; out-of-range indexes return an
   owned empty word. OS argument vectors cannot contain embedded NUL bytes.
   Windows snapshots the Unicode command line, rather than narrow CRT argv.
   Setup/shutdown are entry/lifetime operations, not concurrent mutation APIs. */
void freak_v4_process_setup_args(int64_t argc, int64_t argv);
int64_t freak_v4_process_args_count(void);
int64_t freak_v4_process_arg(int64_t index);

/* Checked scalar-result adapter for the same immutable snapshot. Valid indexes,
   including valid empty arguments, return tag 1 and a fresh owned word. Negative
   and out-of-range indexes return tag 0 and a fresh nonempty owned diagnostic,
   without printing. Both nonnull output pointers must designate distinct slots;
   invalid slots are a private fatal boundary. Caller drops/transfers the payload.
   This void/outslot ABI does not expose a C struct or a public FREAK Result ABI. */
void freak_v4_process_arg_checked(int64_t index, int64_t *out_is_ok,
                                  int64_t *out_payload);
void freak_v4_process_shutdown_args(void);

/* Borrows path. Success (tag 1) and failure (tag 0) both transfer exactly one
   independently owned word to the caller. Empty readable files are success.
   Sized UTF-8 contents preserve NUL; paths reject NUL. Reads checked regular
   files, without waiting on a POSIX FIFO. Ordinary failures return nonempty
   errors without printing. Allocation failure preventing any error owner is
   fatal. Both output pointers are required and must designate distinct slots.
   The adapter deliberately avoids platform-dependent C struct return ABIs. */
void freak_v4_fs_read(int64_t path, int64_t *out_is_ok, int64_t *out_payload);
int64_t freak_v4_fs_read_or_empty(int64_t path);
int64_t freak_v4_process_arg_or_empty(int64_t index);

/* V3.5's time::, process:: and fs:: builtins over the same runtime calls
   V3.5's LLVM backend makes, so V4 programs see V3.5's behaviour (fs::write
   and fs::append end the program with V3.5's message when the file cannot be
   written; fs::exists and fs::delete answer 1 or 0; process::env gives back
   "" for an unset name). Word inputs borrow live owned words; word results
   are fresh owners, also when the V3.5 call answers static storage. Native
   targets only (not the wasm32 runtime), except process::exit. */
int64_t freak_v4_time_now_ms(void);
int64_t freak_v4_time_monotonic_ns(void);
void freak_v4_time_sleep(int64_t milliseconds);
int64_t freak_v4_process_pid(void);
void freak_v4_process_exit(int64_t code);
int64_t freak_v4_process_platform_name(void);
int64_t freak_v4_process_env(int64_t name);
void freak_v4_fs_write(int64_t path, int64_t content);
void freak_v4_fs_append(int64_t path, int64_t content);
int64_t freak_v4_fs_exists(int64_t path);
int64_t freak_v4_fs_delete(int64_t path);

/* V3.5's directory and shell builtins (native targets only): fs::list_dir
   gives back the entry names joined by "|" ("" when the directory cannot be
   read), process::exec the shell's exit status, process::exec_capture the
   shell's standard output, process::input one line of standard input. The
   shell calls flush standard output and error first. Word results are
   fresh owners; the platform probes answer 1 or 0. */
int64_t freak_v4_fs_list_dir(int64_t path);
void freak_v4_fs_make_dir(int64_t path);
int64_t freak_v4_process_exec(int64_t command);
int64_t freak_v4_process_exec_capture(int64_t command);
void freak_v4_process_set_env(int64_t name, int64_t value);
int64_t freak_v4_process_input(void);
/* V3.5's ask(prompt): prints the lent prompt, answers one line of stdin. */
int64_t freak_v4_ask(int64_t prompt);
int64_t freak_v4_process_executable_path(void);
int64_t freak_v4_process_stdout_is_terminal(void);
int64_t freak_v4_process_platform_is_windows(void);

/* V3.5's shell-free command tickets (freak_runtime.h has the contract):
   word arguments are lent, error/stdout/stderr give back fresh owners and
   stdout_bytes/stderr_bytes fresh ByteBuffers; the inherit variants flush
   standard output and error first. Native targets only. */
int64_t freak_v4_process_command_new(int64_t executable);
void freak_v4_process_command_arg(int64_t ticket, int64_t argument);
void freak_v4_process_command_cwd(int64_t ticket, int64_t directory);
void freak_v4_process_command_env(int64_t ticket, int64_t name, int64_t value);
void freak_v4_process_command_unset_env(int64_t ticket, int64_t name);
int64_t freak_v4_process_command_spawn(int64_t ticket, int64_t timeout_ms, int64_t stdout_limit, int64_t stderr_limit);
int64_t freak_v4_process_command_run(int64_t ticket, int64_t timeout_ms, int64_t stdout_limit, int64_t stderr_limit);
int64_t freak_v4_process_command_spawn_inherit(int64_t ticket, int64_t timeout_ms);
int64_t freak_v4_process_command_run_inherit(int64_t ticket, int64_t timeout_ms);
int64_t freak_v4_process_command_wait(int64_t ticket);
int64_t freak_v4_process_command_poll(int64_t ticket);
void freak_v4_process_command_terminate(int64_t ticket);
int64_t freak_v4_process_command_status(int64_t ticket);
int64_t freak_v4_process_command_exit_code(int64_t ticket);
int64_t freak_v4_process_command_signal(int64_t ticket);
int64_t freak_v4_process_command_error(int64_t ticket);
int64_t freak_v4_process_command_stdout(int64_t ticket);
int64_t freak_v4_process_command_stderr(int64_t ticket);
int64_t freak_v4_process_command_stdout_bytes(int64_t ticket);
int64_t freak_v4_process_command_stderr_bytes(int64_t ticket);
void freak_v4_process_command_release(int64_t ticket);
void freak_v4_process_command_stdin_pipe(int64_t ticket);
int64_t freak_v4_process_command_write(int64_t ticket, int64_t text);
int64_t freak_v4_process_command_stdin_pending(int64_t ticket);
void freak_v4_process_command_close_stdin(int64_t ticket);

/* V3.5's checked file system surface (fs::*_checked, fs::*_ticket,
   fs::result_*, fs::sha256_bytes; freak_runtime.h has each contract): the
   same parameters as V3.5's, every one an i64 (ints, tickets, lent words,
   ByteBuffer handles); word answers are fresh owners, bool answers 1 or 0.
   Native targets only. */
int64_t freak_v4_fs_result_bytes(int64_t a0);
int64_t freak_v4_fs_set_mode_relative_checked(int64_t a0, int64_t a1, int64_t a2);
int64_t freak_v4_fs_rename_relative_new_checked(int64_t a0, int64_t a1, int64_t a2, int64_t a3);
int64_t freak_v4_fs_rename_relative_new_from_workspace_checked(int64_t a0, int64_t a1, int64_t a2, int64_t a3);
int64_t freak_v4_fs_rename_relative_new_into_workspace_checked(int64_t a0, int64_t a1, int64_t a2, int64_t a3);
int64_t freak_v4_fs_directory_identity_ticket(int64_t a0);
int64_t freak_v4_fs_open_dir_ticket(int64_t a0);
int64_t freak_v4_fs_read_bytes_limit_ticket(int64_t a0, int64_t a1);
int64_t freak_v4_fs_read_relative_ticket(int64_t a0, int64_t a1);
int64_t freak_v4_fs_read_source_relative_ticket(int64_t a0, int64_t a1);
int64_t freak_v4_fs_read_relative_bytes_ticket(int64_t a0, int64_t a1);
int64_t freak_v4_fs_read_relative_bytes_limit_ticket(int64_t a0, int64_t a1, int64_t a2);
int64_t freak_v4_fs_write_relative_bytes_checked(int64_t a0, int64_t a1, int64_t a2);
int64_t freak_v4_fs_remove_temp_dir_checked(int64_t a0);
int64_t freak_v4_fs_publish_temp_dir_checked(int64_t a0, int64_t a1, int64_t a2);
int64_t freak_v4_fs_result_completed(int64_t a0);
int64_t freak_v4_fs_lock_dir_ticket(int64_t a0, int64_t a1);
int64_t freak_v4_fs_private_dir_checked(int64_t a0);
int64_t freak_v4_fs_lock_dir_new_ticket(int64_t a0, int64_t a1);
int64_t freak_v4_fs_abort_new_lock_checked(int64_t a0);
int64_t freak_v4_fs_temp_dir_ticket(int64_t a0, int64_t a1);
int64_t freak_v4_fs_remove_relative_file_checked(int64_t a0, int64_t a1);
int64_t freak_v4_fs_mkdir_relative_checked(int64_t a0, int64_t a1);
int64_t freak_v4_fs_open_relative_dir_ticket(int64_t a0, int64_t a1);
int64_t freak_v4_fs_list_dir_ticket(int64_t a0);
int64_t freak_v4_fs_result_missing(int64_t a0);
int64_t freak_v4_fs_directory_path_ticket(int64_t a0);
int64_t freak_v4_fs_rename_new_checked(int64_t a0, int64_t a1);
int64_t freak_v4_fs_read_ticket(int64_t a0);
int64_t freak_v4_fs_read_bytes_ticket(int64_t a0);
int64_t freak_v4_fs_read_source_ticket(int64_t a0);
int64_t freak_v4_fs_write_checked(int64_t a0, int64_t a1);
int64_t freak_v4_fs_write_bytes_checked(int64_t a0, int64_t a1);
int64_t freak_v4_fs_append_checked(int64_t a0, int64_t a1);
int64_t freak_v4_fs_rename_checked(int64_t a0, int64_t a1);
int64_t freak_v4_fs_mkdir_checked(int64_t a0);
int64_t freak_v4_fs_remove_checked(int64_t a0);
int64_t freak_v4_fs_rmdir_checked(int64_t a0);
int64_t freak_v4_fs_exclusive_create(int64_t a0, int64_t a1);
int64_t freak_v4_fs_temp_dir(int64_t a0, int64_t a1);
int64_t freak_v4_fs_canonical_path(int64_t a0);
int64_t freak_v4_fs_stat_checked(int64_t a0);
int64_t freak_v4_fs_list_dir_checked(int64_t a0);
int64_t freak_v4_fs_result_ok(int64_t a0);
int64_t freak_v4_fs_result_word(int64_t a0);
int64_t freak_v4_fs_result_error(int64_t a0);
int64_t freak_v4_fs_result_kind(int64_t a0);
int64_t freak_v4_fs_result_size(int64_t a0);
int64_t freak_v4_fs_result_mode(int64_t a0);
int64_t freak_v4_fs_result_modified_ms(int64_t a0);
int64_t freak_v4_fs_result_changed_ms(int64_t a0);
int64_t freak_v4_fs_result_executable(int64_t a0);
int64_t freak_v4_fs_result_count(int64_t a0);
int64_t freak_v4_fs_result_entry(int64_t a0, int64_t a1);
void freak_v4_fs_result_release(int64_t a0);
int64_t freak_v4_fs_sha256_bytes(int64_t a0);

/* V3.5's TCP calls (native targets only): legacy socket numbers and the
   managed tcp::socket_* handles (freak_runtime.h has each contract); words
   are lent, received words fresh owners, eof 1 or 0. */
int64_t freak_v4_tcp_connect(int64_t host, int64_t port);
int64_t freak_v4_tcp_send(int64_t socket, int64_t data);
int64_t freak_v4_tcp_recv(int64_t socket, int64_t max_bytes);
int64_t freak_v4_tcp_recv_all(int64_t socket, int64_t max_bytes);
void freak_v4_tcp_close(int64_t socket);
int64_t freak_v4_tcp_socket_connect(int64_t host, int64_t port);
int64_t freak_v4_tcp_socket_listen(int64_t host, int64_t port, int64_t backlog);
int64_t freak_v4_tcp_socket_accept(int64_t listener);
int64_t freak_v4_tcp_socket_status(int64_t handle);
int64_t freak_v4_tcp_socket_eof(int64_t handle);
int64_t freak_v4_tcp_socket_local_port(int64_t handle);
int64_t freak_v4_tcp_socket_send(int64_t handle, int64_t source, int64_t offset, int64_t count);
int64_t freak_v4_tcp_socket_send_all(int64_t handle, int64_t source, int64_t offset, int64_t count);
int64_t freak_v4_tcp_socket_receive(int64_t handle, int64_t destination, int64_t max_bytes);
void freak_v4_tcp_socket_set_timeout(int64_t handle, int64_t receive_ms, int64_t send_ms);
void freak_v4_tcp_socket_close(int64_t handle);

/* V3.5's json_document:: builtins (native targets only; freak_runtime.h
   has each contract): int document and node tickets, words lent, word and
   ByteBuffer answers fresh owners, ByteBuffer arguments lent. */
int64_t freak_v4_json_document_new(void);
int64_t freak_v4_json_document_parse(int64_t a0);
int64_t freak_v4_json_document_parse_bytes(int64_t a0);
int64_t freak_v4_json_document_ok(int64_t a0);
int64_t freak_v4_json_document_error(int64_t a0);
int64_t freak_v4_json_document_error_position(int64_t a0);
int64_t freak_v4_json_document_root(int64_t a0);
int64_t freak_v4_json_document_set_root(int64_t a0, int64_t a1);
void freak_v4_json_document_release(int64_t a0);
int64_t freak_v4_json_document_kind(int64_t a0, int64_t a1);
int64_t freak_v4_json_document_count(int64_t a0, int64_t a1);
int64_t freak_v4_json_document_array_get(int64_t a0, int64_t a1, int64_t a2);
int64_t freak_v4_json_document_object_get(int64_t a0, int64_t a1, int64_t a2);
int64_t freak_v4_json_document_object_get_bytes(int64_t a0, int64_t a1, int64_t a2);
int64_t freak_v4_json_document_object_key_bytes(int64_t a0, int64_t a1, int64_t a2);
int64_t freak_v4_json_document_bool_value(int64_t a0, int64_t a1);
int64_t freak_v4_json_document_number_text(int64_t a0, int64_t a1);
int64_t freak_v4_json_document_string_word(int64_t a0, int64_t a1);
int64_t freak_v4_json_document_string_bytes(int64_t a0, int64_t a1);
int64_t freak_v4_json_document_make_null(int64_t a0);
int64_t freak_v4_json_document_make_bool(int64_t a0, int64_t a1);
int64_t freak_v4_json_document_make_number(int64_t a0, int64_t a1);
int64_t freak_v4_json_document_make_string(int64_t a0, int64_t a1);
int64_t freak_v4_json_document_make_string_bytes(int64_t a0, int64_t a1);
int64_t freak_v4_json_document_make_array(int64_t a0);
int64_t freak_v4_json_document_make_object(int64_t a0);
int64_t freak_v4_json_document_array_append(int64_t a0, int64_t a1, int64_t a2);
int64_t freak_v4_json_document_object_insert(int64_t a0, int64_t a1, int64_t a2, int64_t a3);
int64_t freak_v4_json_document_object_insert_bytes(int64_t a0, int64_t a1, int64_t a2, int64_t a3);
int64_t freak_v4_json_document_serialize_word(int64_t a0);
int64_t freak_v4_json_document_serialize_bytes(int64_t a0);

/* V3.5's http_server:: builtins (native targets only; freak_runtime.h has
   each contract): int server and request tickets, words and ByteBuffers
   lent, request words (invalid UTF-8 bytes read as U+FFFD) and ByteBuffers
   fresh owners. */
int64_t freak_v4_http_server_open(int64_t a0);
int64_t freak_v4_http_server_bind(int64_t a0, int64_t a1, int64_t a2);
int64_t freak_v4_http_server_status(int64_t a0);
int64_t freak_v4_http_server_error(int64_t a0);
int64_t freak_v4_http_server_local_port(int64_t a0);
void freak_v4_http_server_set_limits(int64_t a0, int64_t a1, int64_t a2, int64_t a3, int64_t a4);
void freak_v4_http_server_set_timeouts(int64_t a0, int64_t a1, int64_t a2, int64_t a3);
void freak_v4_http_server_set_chunk_limits(int64_t a0, int64_t a1, int64_t a2);
void freak_v4_http_server_set_keep_alive(int64_t a0, int64_t a1, int64_t a2);
void freak_v4_http_server_set_max_connections(int64_t a0, int64_t a1);
void freak_v4_http_server_set_workers(int64_t a0, int64_t a1);
int64_t freak_v4_http_server_worker_index(int64_t a0);
void freak_v4_http_server_stop(int64_t a0);
void freak_v4_http_server_close(int64_t a0);
int64_t freak_v4_http_server_next_request(int64_t a0);
int64_t freak_v4_http_server_request_status(int64_t a0);
int64_t freak_v4_http_server_request_error(int64_t a0);
int64_t freak_v4_http_server_request_method(int64_t a0);
int64_t freak_v4_http_server_request_peer_ip(int64_t a0);
int64_t freak_v4_http_server_request_peer_port(int64_t a0);
int64_t freak_v4_http_server_request_target(int64_t a0);
int64_t freak_v4_http_server_request_path(int64_t a0);
int64_t freak_v4_http_server_request_query(int64_t a0);
int64_t freak_v4_http_server_request_header_count(int64_t a0);
int64_t freak_v4_http_server_request_header_name(int64_t a0, int64_t a1);
int64_t freak_v4_http_server_request_header_value(int64_t a0, int64_t a1);
int64_t freak_v4_http_server_request_header_value_bytes(int64_t a0, int64_t a1);
int64_t freak_v4_http_server_request_header_is_trailer(int64_t a0, int64_t a1);
int64_t freak_v4_http_server_request_header_find(int64_t a0, int64_t a1, int64_t a2);
int64_t freak_v4_http_server_request_body(int64_t a0);
int64_t freak_v4_http_server_response_status(int64_t a0, int64_t a1);
int64_t freak_v4_http_server_response_header(int64_t a0, int64_t a1, int64_t a2);
int64_t freak_v4_http_server_send_bytes(int64_t a0, int64_t a1);
int64_t freak_v4_http_server_send_file(int64_t a0, int64_t a1);
int64_t freak_v4_http_server_send_text(int64_t a0, int64_t a1);
void freak_v4_http_server_request_release(int64_t a0);
int64_t freak_v4_http_server_live_servers(void);
int64_t freak_v4_http_server_live_requests(void);
int64_t freak_v4_http_server_live_sockets(void);
int64_t freak_v4_http_server_retained_bytes(void);

/* V3.5's oni:: green tasks (native targets only; docs/oni.md has each
   contract): int handles, bools as 0 or 1. The entry is a V4 task that takes
   one int; summon's gives back nothing, summon_int's an int. */
int64_t freak_v4_oni_summon(void (*entry)(int64_t), int64_t argument);
int64_t freak_v4_oni_summon_int(int64_t (*entry)(int64_t), int64_t argument);
int64_t freak_v4_oni_resume(int64_t a0);
int64_t freak_v4_oni_next_ready(void);
int64_t freak_v4_oni_poll(int64_t a0);
void freak_v4_oni_suspend(void);
int64_t freak_v4_oni_suspend_for(int64_t a0);
void freak_v4_oni_wake(int64_t a0);
void freak_v4_oni_cancel(int64_t a0);
int64_t freak_v4_oni_cancelled(void);
int64_t freak_v4_oni_timed_out(void);
void freak_v4_oni_curfew(int64_t a0);
int64_t freak_v4_oni_current(void);
int64_t freak_v4_oni_state(int64_t a0);
int64_t freak_v4_oni_returned(int64_t a0);
void freak_v4_oni_release(int64_t a0);
void freak_v4_oni_stack_kib(int64_t a0);
int64_t freak_v4_oni_live(void);
int64_t freak_v4_oni_waiting(void);
int64_t freak_v4_oni_ready_count(void);

/* V3.5's word_builder:: builtins over V3.5's generation-checked builder
   table (freak_runtime.c): append borrows a live owned word, finish consumes
   the builder and gives back a fresh owned word; a stale handle, a bad
   capacity or a non-scalar append_char ends the program with V3.5's message.
   Native targets only. */
int64_t freak_v4_word_builder_new(void);
int64_t freak_v4_word_builder_with_capacity(int64_t capacity);
void freak_v4_word_builder_reserve(int64_t builder, int64_t capacity);
int64_t freak_v4_word_builder_capacity(int64_t builder);
int64_t freak_v4_word_builder_length(int64_t builder);
void freak_v4_word_builder_clear(int64_t builder);
void freak_v4_word_builder_append(int64_t builder, int64_t value);
void freak_v4_word_builder_append_char(int64_t builder, int64_t scalar);
void freak_v4_word_builder_append_int(int64_t builder, int64_t value);
int64_t freak_v4_word_builder_finish(int64_t builder);
void freak_v4_word_builder_discard(int64_t builder);

/* V3.5's ByteBuffer (bible 7.14 V3 implementation): an int handle into
   V3.5's generation-checked buffer table in freak_runtime.c, copied by value
   and released explicitly; failed bounds and text operations set the sticky
   status. write_word borrows a live owned word; read_word and to_word give
   back fresh owners. Native targets only. */
int64_t freak_v4_byte_buffer_new(void);
int64_t freak_v4_byte_buffer_with_capacity(int64_t capacity);
void freak_v4_byte_buffer_release(int64_t buffer);
int64_t freak_v4_byte_buffer_status(int64_t buffer);
void freak_v4_byte_buffer_clear_status(int64_t buffer);
void freak_v4_byte_buffer_reserve(int64_t buffer, int64_t capacity);
int64_t freak_v4_byte_buffer_capacity(int64_t buffer);
int64_t freak_v4_byte_buffer_length(int64_t buffer);
int64_t freak_v4_byte_buffer_position(int64_t buffer);
int64_t freak_v4_byte_buffer_remaining(int64_t buffer);
void freak_v4_byte_buffer_clear(int64_t buffer);
void freak_v4_byte_buffer_truncate(int64_t buffer, int64_t length);
void freak_v4_byte_buffer_seek(int64_t buffer, int64_t position);
void freak_v4_byte_buffer_write_byte(int64_t buffer, int64_t value);
void freak_v4_byte_buffer_write_int(int64_t buffer, int64_t value);
void freak_v4_byte_buffer_write_int_be(int64_t buffer, int64_t value);
void freak_v4_byte_buffer_write_word(int64_t buffer, int64_t value);
int64_t freak_v4_byte_buffer_read_byte(int64_t buffer);
int64_t freak_v4_byte_buffer_read_int(int64_t buffer);
int64_t freak_v4_byte_buffer_read_int_be(int64_t buffer);
int64_t freak_v4_byte_buffer_read_word(int64_t buffer, int64_t length);
int64_t freak_v4_byte_buffer_byte_at(int64_t buffer, int64_t index);
void freak_v4_byte_buffer_set_byte(int64_t buffer, int64_t index, int64_t value);
int64_t freak_v4_byte_buffer_slice(int64_t buffer, int64_t offset, int64_t length);
int64_t freak_v4_byte_buffer_to_word(int64_t buffer);

/* V3.5's math:: builtins: the C library functions over binary64 (V3.5's
   freak_llvm_math_* call the same ones), so V4 prints what V3.5 prints. Native
   targets only: the wasm32 runtime has no libm. */
double freak_v4_math_sqrt(double value);
double freak_v4_math_pow(double base, double exponent);
double freak_v4_math_sin(double value);
double freak_v4_math_cos(double value);
double freak_v4_math_tan(double value);
double freak_v4_math_floor(double value);
double freak_v4_math_ceil(double value);
