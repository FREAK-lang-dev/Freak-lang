"""Keep a shared local graph current while one or more MCP clients are connected."""
import os
import subprocess
import sys
import threading

# Every client loads the whole snapshot before its first answer. Allow for a
# cold disk, but stop a server that hangs so refresh and setup can report it.
# ensure.py uses the same limit for one-shot queries. Raise it if loading a
# larger snapshot gets close to the limit.
SNAPSHOT_LOAD_TIMEOUT_SECONDS = 30


def stamp(path):
    try:
        info = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        # Git lists a deleted file until the deletion is staged, even if its
        # directory has become a file.
        return None
    return info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def snapshot_id(path):
    # Rename preserves the inode and modification time, but can change ctime.
    info = stamp(path)
    return info[:3] if info else None


def inventory(root):
    import build

    return [(name, stamp(root / name.decode("utf-8"))) for name in build.tracked(root)]


def acquire(lock):
    # The OS releases the election lock even if a client crashes.
    if os.name == "nt":
        import msvcrt
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except PermissionError:
            return False
    else:
        import fcntl
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
    return True


def validate(binary, candidate):
    subprocess.run([binary, "serve", candidate], stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, check=True,
                   timeout=SNAPSHOT_LOAD_TIMEOUT_SECONDS)


def watch(root, graph, binary, workers, stop, interval=1.0):
    import build

    with graph.with_suffix(".lock").open("a+b") as lock:
        while not acquire(lock):
            if stop.wait(interval):
                return
        previous = attempted = None
        while not stop.is_set():
            try:
                # Also reconcile external replacements, e.g. a manual build
                # that started earlier and published after the watcher.
                current = inventory(root), snapshot_id(graph)
                # Reconcile offline edits on startup. Coalesce bursts of saves
                # by waiting for two matching inventories before rebuilding.
                if current != attempted and (previous is None or current == previous):
                    def publish(candidate):
                        nonlocal attempted
                        # Validate using the same loader clients use. Recheck
                        # inputs so a save during indexing cannot publish a mix.
                        validate(binary, candidate)
                        if stop.is_set() or inventory(root) != current[0]:
                            return False
                        # Remember this candidate, not whatever happens to be
                        # at graph after publication. Another writer can race.
                        attempted = current[0], snapshot_id(candidate)
                        return True

                    attempted = current
                    build.refresh(binary, root, graph, workers, publish=publish, stop=stop)
                previous = current
            except Exception as exc:
                # The last complete snapshot remains usable during a broken
                # edit. The next source or manifest change triggers a retry.
                print(f"freak_graph refresh failed: {exc}", file=sys.stderr, flush=True)
            stop.wait(interval)


def serve(binary, graph, incoming):
    # FREAK processes requests independently. Pass bytes through unchanged
    # and drain pending replies before switching to a new immutable snapshot.
    server = version = None
    try:
        for line in incoming:
            latest = stamp(graph)
            if server is None or (latest is not None and latest != version):
                if server is not None:
                    server.stdin.close()
                    server.wait()
                server = subprocess.Popen([binary, "serve", graph], stdin=subprocess.PIPE)
                version = latest
            server.stdin.write(line)
            server.stdin.flush()
    finally:
        if server is not None:
            server.stdin.close()
            server.wait()


def main():
    import build

    suffix = ".exe" if os.name == "nt" else ""
    binary = build.OUTPUT / ("freak-graph" + suffix)
    workers = {key: build.OUTPUT / ("graph-" + key + suffix) for key in ("v35", "v4")}
    if not all(path.is_file() for path in (build.GRAPH, binary, *workers.values())):
        raise SystemExit("Run python -u tools/code_graph/build.py before starting freak_graph")
    if sys.argv[1:] == ["--refresh"]:
        # A one-shot client closes stdin immediately. Finish reconciliation
        # before it starts a server, using the existing workers without Clang.
        initial = inventory(build.ROOT)

        def publish(candidate):
            validate(binary, candidate)
            if inventory(build.ROOT) != initial:
                raise RuntimeError("Inputs changed during refresh")
            return True

        build.refresh(binary, build.ROOT, build.GRAPH, workers, publish=publish)
        return
    stop = threading.Event()
    watcher = threading.Thread(target=watch, args=(build.ROOT, build.GRAPH, binary, workers, stop))
    watcher.start()
    try:
        serve(binary, build.GRAPH, sys.stdin.buffer)
    finally:
        stop.set()
        watcher.join()


if __name__ == "__main__":
    main()
