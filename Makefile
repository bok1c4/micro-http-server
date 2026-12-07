# Builds every program in the repository into bin/.
CC ?= cc
CFLAGS ?= -Wall -Wextra -g

BIN_DIR = bin

PROGRAMS = $(BIN_DIR)/showip \
           $(BIN_DIR)/simple_server \
           $(BIN_DIR)/server \
           $(BIN_DIR)/client \
           $(BIN_DIR)/poll_server \
           $(BIN_DIR)/select_server

all: $(PROGRAMS)

$(BIN_DIR):
	mkdir -p $(BIN_DIR)

$(BIN_DIR)/showip: ip_from_domain/showip.c | $(BIN_DIR)
	$(CC) $(CFLAGS) -o $@ $<

$(BIN_DIR)/simple_server: simple_server_example/simple_server.c | $(BIN_DIR)
	$(CC) $(CFLAGS) -o $@ $<

$(BIN_DIR)/server: micro-server/singleClientConnection/server.c | $(BIN_DIR)
	$(CC) $(CFLAGS) -o $@ $<

$(BIN_DIR)/client: micro-server/singleClientConnection/client.c | $(BIN_DIR)
	$(CC) $(CFLAGS) -o $@ $<

$(BIN_DIR)/poll_server: micro-server/chat-application/poll-version/pollServer.c | $(BIN_DIR)
	$(CC) $(CFLAGS) -o $@ $<

$(BIN_DIR)/select_server: micro-server/chat-application/select-version/selectServer.c | $(BIN_DIR)
	$(CC) $(CFLAGS) -o $@ $<

# Starts each program and talks to it over real sockets (Python 3,
# standard library only). The single-client server runs first: it does not
# set SO_REUSEADDR, so it cannot bind 4242 while connections the chat
# servers left behind are in TIME_WAIT.
test: all
	python3 tests/test_programs.py -v ShowIp SimpleServer SingleClient
	python3 tests/test_programs.py -v PollChat SelectChat

clean:
	rm -rf $(BIN_DIR)

.PHONY: all test clean
