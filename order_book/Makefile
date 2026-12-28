# Builds the engine in two versions, and the tests.
#
#   make            both versions of the engine
#   make test       unit tests, with the checkers of the compiler (see SANITIZE below)
#   make timing     the versions of the timing table: each one changes a single thing
#   make build/filter_itch   the small filter for the check against the Python reference
#   make NATIVE=1   use all instructions of this machine (for timing on one machine)
#   make browser    the engine for a web page (WebAssembly). Needs the Python package ziglang: pip install ziglang
#   make same-output   checks that the browser build and the normal build write the same files. Needs node.

CXX ?= g++
CXXFLAGS ?= -O3 -std=c++17 -Wall -Wextra -Wpedantic
ifdef NATIVE
CXXFLAGS += -march=native
endif

# The checkers of the compiler: address and undefined behaviour. From macOS 26 on, a program with the address checker
# of Apple's compiler can hang before main() (github.com/llvm/llvm-project/issues/200447). So on macOS the tests run
# with the second one only. With a newer compiler: make test SANITIZE=address,undefined
ifeq ($(shell uname -s),Darwin)
SANITIZE ?= undefined
else
SANITIZE ?= address,undefined
endif
CHECKED = -O1 -g -std=c++17 -Wall -Wextra -Wpedantic -fsanitize=$(SANITIZE) -fno-sanitize-recover=undefined

HEADERS = $(wildcard src/*.hpp src/simple/*.hpp)

all: build/itch_engine build/itch_engine_simple

build/itch_engine: src/main.cpp $(HEADERS)
	@mkdir -p build
	$(CXX) $(CXXFLAGS) -o $@ src/main.cpp

# The same program with std::map and std::unordered_map, for the speed comparison.
build/itch_engine_simple: src/main.cpp $(HEADERS)
	@mkdir -p build
	$(CXX) $(CXXFLAGS) -DSIMPLE_CONTAINERS -o $@ src/main.cpp

# Versions for the timing table: each one changes a single thing.
#   no_prefetch    the fast version without loading ahead of time
#   simple_book    std::map for the book, the fast order store
#   simple_store   the fast book, std::unordered_map for the orders
build/itch_engine_no_prefetch: src/main.cpp $(HEADERS)
	@mkdir -p build
	$(CXX) $(CXXFLAGS) -DNO_PREFETCH -o $@ src/main.cpp

build/itch_engine_simple_book: src/main.cpp $(HEADERS)
	@mkdir -p build
	$(CXX) $(CXXFLAGS) -DSIMPLE_BOOK -o $@ src/main.cpp

build/itch_engine_simple_store: src/main.cpp $(HEADERS)
	@mkdir -p build
	$(CXX) $(CXXFLAGS) -DSIMPLE_STORE -o $@ src/main.cpp

timing: all build/itch_engine_no_prefetch build/itch_engine_simple_book build/itch_engine_simple_store

# The engine with the checkers of the compiler switched on. Slow, for tests on a small file.
build/itch_engine_checked: src/main.cpp $(HEADERS) Makefile
	@mkdir -p build
	$(CXX) $(CHECKED) -o $@ src/main.cpp

build/test_units: tests/test_units.cpp $(HEADERS) Makefile
	@mkdir -p build
	$(CXX) $(CHECKED) -o $@ tests/test_units.cpp

build/test_units_simple: tests/test_units.cpp $(HEADERS) Makefile
	@mkdir -p build
	$(CXX) $(CHECKED) -DSIMPLE_CONTAINERS -o $@ tests/test_units.cpp

test: build/test_units build/test_units_simple
	./build/test_units
	./build/test_units_simple

# A small C program that only counts messages and cuts out the chosen symbols. It shares no code with the engine.
build/filter_itch: tools/filter_itch.c
	@mkdir -p build
	$(CC) -O2 -Wall -Wextra -o $@ tools/filter_itch.c

# The same engine for a web page. The page in docs/ carries this file inside it. The file is in the repository,
# so `make same-output` needs no ziglang. `make -B browser` builds it again.
ZIG ?= python3 -m ziglang
browser/engine.wasm: browser/engine_browser.cpp $(HEADERS)
	$(ZIG) c++ -target wasm32-wasi -std=c++17 -O3 -s -mexec-model=reactor -I src -o $@ browser/engine_browser.cpp
	chmod 644 $@

browser: browser/engine.wasm

# A made-up feed of one million messages goes through both builds. Every output file must be the same.
same-output: build/itch_engine
	node browser/check_same_output.js

clean:
	rm -rf build

.PHONY: all test timing browser same-output clean
