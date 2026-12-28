// Command line program around the engine.
//
//   itch_engine INPUT [options]
//
// INPUT is one unpacked day of the Nasdaq TotalView-ITCH 5.0 feed, or - for standard input.
// Example:
//   gzip -dc 10302019.NASDAQ_ITCH50.gz | ./build/itch_engine - --out out/20191030 --symbols SPY,QQQ

#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <string>
#include <vector>

#include <sys/resource.h>

#include "engine.hpp"
#include "input.hpp"

namespace {

void usage() {
    std::fprintf(stderr,
                 "usage: itch_engine INPUT [options]\n"
                 "  INPUT                     one unpacked day of the feed, or - for standard input\n"
                 "  --out PREFIX              start of the output file names\n"
                 "  --symbols A,B,C           symbols that get output files\n"
                 "  --snapshots T1,T2,...     write the price levels of these symbols at these times\n"
                 "  --snapshot-dollars N      how deep a snapshot goes into each side (default 6000000)\n"
                 "  --trace FROM-TO           write every message of these symbols in this time window\n"
                 "  --count-only              only count the messages by type, build no book\n"
                 "times are written as HH:MM:SS or HH:MM:SS.fraction\n");
    std::exit(2);
}

std::vector<std::string> split(const std::string& text, char separator) {
    std::vector<std::string> parts;
    size_t start = 0;
    while (start <= text.size()) {
        const size_t end = text.find(separator, start);
        const size_t stop = end == std::string::npos ? text.size() : end;
        if (stop > start) parts.push_back(text.substr(start, stop - start));
        start = stop + 1;
    }
    return parts;
}

// Turns HH:MM:SS or HH:MM:SS.fraction into nanoseconds since midnight.
uint64_t parse_time(const std::string& text) {
    unsigned hours = 0, minutes = 0, seconds = 0;
    int used = 0;
    if (std::sscanf(text.c_str(), "%u:%u:%u%n", &hours, &minutes, &seconds, &used) != 3) {
        std::fprintf(stderr, "cannot read the time %s\n", text.c_str());
        std::exit(2);
    }
    uint64_t ns = (hours * 3600ull + minutes * 60ull + seconds) * NS_PER_SECOND;
    if (static_cast<size_t>(used) < text.size() && text[static_cast<size_t>(used)] == '.') {
        uint64_t unit = NS_PER_SECOND / 10;
        for (size_t i = static_cast<size_t>(used) + 1; i < text.size() && unit > 0; ++i, unit /= 10) {
            if (text[i] < '0' || text[i] > '9') break;
            ns += static_cast<uint64_t>(text[i] - '0') * unit;
        }
    }
    return ns;
}

long peak_memory_mb() {
    struct rusage usage {};
    getrusage(RUSAGE_SELF, &usage);
#ifdef __APPLE__
    return usage.ru_maxrss / (1024 * 1024);  // macOS reports bytes
#else
    return usage.ru_maxrss / 1024;  // Linux reports kilobytes
#endif
}

// The memory that the program allocated itself, without the pages of a mapped input file.
// Only Linux reports this number. Elsewhere the function returns -1.
long own_memory_mb() {
    long kb = -1;
    if (FILE* f = std::fopen("/proc/self/status", "r")) {
        char line[256];
        while (std::fgets(line, sizeof line, f))
            if (std::sscanf(line, "RssAnon: %ld", &kb) == 1) break;
        std::fclose(f);
    }
    return kb < 0 ? -1 : kb / 1024;
}

}  // namespace

int main(int argc, char** argv) {
    Options options;
    std::string input_path;
    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        auto value = [&]() -> std::string {
            if (i + 1 >= argc) usage();
            return argv[++i];
        };
        if (arg == "--out") {
            options.out = value();
        } else if (arg == "--symbols") {
            options.symbols = split(value(), ',');
        } else if (arg == "--snapshots") {
            for (const std::string& t : split(value(), ',')) options.snapshot_times.push_back(parse_time(t));
        } else if (arg == "--snapshot-dollars") {
            options.snapshot_dollars = std::strtoull(value().c_str(), nullptr, 10);
        } else if (arg == "--trace") {
            const std::vector<std::string> window = split(value(), '-');
            if (window.size() != 2) usage();
            options.trace_from = parse_time(window[0]);
            options.trace_to = parse_time(window[1]);
        } else if (arg == "--count-only") {
            options.count_only = true;
        } else if (arg == "-" || arg.empty() || arg[0] != '-') {
            if (!input_path.empty()) usage();
            input_path = arg;
        } else {
            usage();
        }
    }
    if (input_path.empty()) usage();

    try {
        Input input(input_path);
        Engine engine(options);
        const auto start = std::chrono::steady_clock::now();
        // The messages are taken in small batches, so that the engine can ask the processor to load
        // the memory of a message a few messages before it is handled (see engine.hpp).
        constexpr size_t BATCH = 16;
        const uint8_t* messages[BATCH];
        uint16_t lengths[BATCH];
        while (const size_t n = input.next_batch(messages, lengths, BATCH)) {
#ifndef NO_PREFETCH
            for (size_t i = 0; i < n; ++i) engine.prefetch_order_and_book(messages[i], lengths[i]);
            for (size_t i = 0; i < n; ++i) engine.prefetch_levels(messages[i], lengths[i]);
#endif
            for (size_t i = 0; i < n; ++i) engine.on_message(messages[i], lengths[i]);
        }
        engine.finish();
        const double seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();

        const long peak = peak_memory_mb(), own = own_memory_mb();
        engine.print_summary(stdout, seconds, input.bytes(), input.cut_short(), peak, own);
        if (!options.out.empty()) {
            const std::string path = options.out + ".summary.txt";
            if (FILE* f = std::fopen(path.c_str(), "w")) {
                engine.print_summary(f, seconds, input.bytes(), input.cut_short(), peak, own);
                std::fclose(f);
            }
        }
        if (input.failed()) {
            std::fprintf(stderr, "error: the input could not be read to its end\n");
            return 2;
        }
        if (engine.write_failed()) {
            std::fprintf(stderr, "error: an output file could not be written to its end\n");
            return 2;
        }
        return input.cut_short() ? 1 : 0;
    } catch (const std::exception& error) {
        std::fprintf(stderr, "error: %s\n", error.what());
        return 2;
    }
}
