# micro-http-server

Small C programs for learning POSIX sockets, up to a chat server written with poll() and with select().

`systems` · `C` `POSIX sockets` · [![ci](https://github.com/bok1c4/micro-http-server/actions/workflows/ci.yml/badge.svg)](https://github.com/bok1c4/micro-http-server/actions/workflows/ci.yml) · [bok1c4.com](https://bok1c4.com/#work)

## What it is

micro-http-server is a set of small C programs for learning socket programming on POSIX systems, committed in September 2024: a hostname lookup, a server that accepts one connection, a client and server that exchange messages, and a multi-client chat server written twice, once with `poll()` and once with `select()`. Despite the repository's name, none of the programs speaks HTTP yet: they work with raw TCP bytes. Each program is one `.c` file with no dependencies beyond the C library.

## How it works

### Components

```mermaid
flowchart LR
  subgraph lookup["ip_from_domain/"]
    SHOWIP["showip HOSTNAME"]
  end
  subgraph simple["simple_server_example/"]
    SIMPLE["simple_server :8081"]
  end
  subgraph single["micro-server/singleClientConnection/"]
    CLIENT["client MESSAGE"]
    SERVER["server 127.0.0.1:4242"]
  end
  subgraph chat["micro-server/chat-application/"]
    POLL["poll_server :4242"]
    SELECT["select_server :4242"]
  end
  DNS(["resolver: getaddrinfo"])
  NC(["any TCP client, e.g. nc"])

  SHOWIP --> DNS
  NC --> SIMPLE
  CLIENT -- "one message" --> SERVER
  SERVER -- "Got your message." --> CLIENT
  NC --> POLL
  NC --> SELECT
```

| Program (`bin/`) | Source | What it does |
|---|---|---|
| `showip` | `ip_from_domain/showip.c` | Looks up a hostname with `getaddrinfo` (IPv4 and IPv6, TCP) and prints every address with `inet_ntop`. |
| `simple_server` | `simple_server_example/simple_server.c` | Binds port 8081 on the wildcard address (`AI_PASSIVE`), accepts one connection, prints its descriptor and exits. |
| `server` | `micro-server/singleClientConnection/server.c` | Binds `127.0.0.1:4242`, accepts one client, answers every message with `Got your message.` and exits when the client closes. |
| `client` | `micro-server/singleClientConnection/client.c` | Connects to `127.0.0.1:4242`, sends its first argument, prints one reply and exits. |
| `poll_server` | `micro-server/chat-application/poll-version/pollServer.c` | Chat server on port 4242: every message from one client is sent to every other client. Waits with `poll()`. |
| `select_server` | `micro-server/chat-application/select-version/selectServer.c` | The same chat server, waiting with `select()`. |

### The chat servers

Both chat servers run one thread with one loop. The listening socket and every client socket sit in one set: an array of `struct pollfd` for `poll()`, an `fd_set` for `select()`. Each pass of the loop waits until at least one socket is readable, then goes through the set:

- the listening socket is readable: `accept` the new client and add it to the set;
- a client socket is readable: `recv` up to 256 bytes. Zero bytes or an error means the client has gone: close it and remove it from the set. Otherwise `send` the bytes to every socket in the set except the listener and the sender.

```mermaid
sequenceDiagram
  participant A as Client A
  participant B as Client B
  participant S as poll_server
  participant C as Client C
  A->>S: connect
  S->>S: accept, add A to the set
  B->>S: connect
  C->>S: connect
  A->>S: "hello"
  S->>S: poll() reports A readable, recv
  S->>B: "hello"
  S->>C: "hello"
  A->>S: close
  S->>S: recv returns 0, close A, remove it from the set
```

The two versions differ in how they keep the set:

| | `poll_server` | `select_server` |
|---|---|---|
| Set | `struct pollfd` array, starts at 5 entries, doubled with `realloc` when full | `fd_set` bit mask plus the highest descriptor, `fdmax` |
| Wait | `poll(pfds, fd_count, -1)` | `select(fdmax + 1, ...)` on a copy of the mask, because `select` overwrites it |
| Removing a client | The last entry is copied over the removed one | `FD_CLR` |
| Limit | Memory | Descriptors below `FD_SETSIZE` (usually 1024); larger ones are refused |

Both look up their listening address with `getaddrinfo` and bind the first one that works, so the same code serves IPv4 or IPv6, and both set `SO_REUSEADDR` so a restart can bind port 4242 at once.

## Design decisions

Points marked *(inferred)* are my reading of the code and are not stated in the repository.

- **One loop instead of one thread per client.** The chat servers handle every client in one thread by waiting on all sockets at once. Nothing is shared between threads, so nothing needs a lock.
- **The same server twice.** `poll` and `select` versions of the same program, so the two calls can be compared on identical logic. *(Inferred: the side-by-side layout suggests comparison was the purpose.)*
- **Read only what is ready.** The sockets are blocking, but a server calls `recv` only on a socket the wait reported as readable.
- **Bytes, not messages.** A chat message is whatever one `recv` returns (up to 256 bytes); there is no framing and no user names.
- **A client's failure stays its own.** The chat servers ignore SIGPIPE, so a `send` to a client that has already reset its connection returns an error instead of ending the server.
- **Addresses from `getaddrinfo`.** `showip`, `simple_server` and the chat servers ask the resolver for addresses instead of filling in `sockaddr_in` by hand, which keeps them independent of IPv4 or IPv6. The single-client pair fills in `127.0.0.1` directly.
- **Tests from outside.** The programs are small `main` functions, so `tests/test_programs.py` starts each one and talks to it over real sockets, rather than calling its functions.

## Running it

You need a C compiler, `make`, and Python 3 for the tests. It builds and is tested on Linux; `tests/test_programs.py` reads `/proc/net/tcp`, so the tests run on Linux only.

```bash
make
```

Tests, as CI runs them (`.github/workflows/ci.yml`):

```bash
make test
```

```bash
make test-sanitize
```

`make test-sanitize` rebuilds with AddressSanitizer and UBSan and runs the same tests.

Look up a host:

```bash
./bin/showip localhost
```

The single-client pair, in two terminals:

```bash
./bin/server
```

```bash
./bin/client "hello"
```

A chat server, then connect two or more clients from other terminals with netcat and type:

```bash
./bin/poll_server
```

```bash
nc 127.0.0.1 4242
```

`./bin/select_server` works the same way. Both chat servers use port 4242, so run one at a time.

## Scaling and next steps

Everything here is a proposal; none of it is built. The repository holds no load measurements, so the limits are read from the code.

### Limits visible in the code

| Where | What limits it | Proposed step |
|---|---|---|
| Waiting | `poll` and `select` hand back the whole set and the loop scans every entry on each wake-up, so the cost grows with the number of clients, not with the number that are active. `select` also stops at `FD_SETSIZE`. | `epoll` on Linux (`kqueue` on BSD and macOS): the kernel returns only the ready sockets. |
| Sending | Sockets are blocking. One client that stops reading fills its socket buffer, and the next `send` to it blocks the whole server. | Non-blocking sockets, a send queue per client, and waiting for writability as well as readability. |
| Messages | A message is one `recv` of up to 256 bytes, so a long message is split, and two quick messages can arrive as one. | A framing rule: lines ending in `\n`, or a length prefix. |
| One thread | One core does all the work. | Several event loops, one per core, with clients spread across them (`SO_REUSEPORT` listeners). |
| Single-client server | Serves one client, then exits. | Loop on `accept`, as the chat servers do. |

### Next steps

- HTTP, as the name promises: parse a request line and headers from the bytes the server already reads, and answer with a status line, headers and a body.
- Names for chat clients, and a message to the others when someone joins or leaves.
