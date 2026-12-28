// Reads the feed message by message.
//
// A regular file is mapped into memory, so the messages are read in place.
// Anything else, such as a pipe from gzip, is read through a buffer.
#pragma once

#include <cerrno>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <stdexcept>
#include <string>
#include <vector>

#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

#include "itch.hpp"

class Input {
public:
    // path is a file name, or "-" for standard input.
    explicit Input(const std::string& path) {
        fd_ = path == "-" ? 0 : ::open(path.c_str(), O_RDONLY);
        if (fd_ < 0) throw std::runtime_error("cannot open " + path);
        struct stat info {};
        if (::fstat(fd_, &info) == 0 && S_ISREG(info.st_mode) && info.st_size > 0) {
            size_ = static_cast<size_t>(info.st_size);
            void* p = ::mmap(nullptr, size_, PROT_READ, MAP_PRIVATE, fd_, 0);
            if (p != MAP_FAILED) {
                map_ = static_cast<const uint8_t*>(p);
                ::madvise(p, size_, MADV_SEQUENTIAL);
            }
        }
        if (!map_) buffer_.resize(static_cast<size_t>(8) << 20);
    }

    ~Input() {
        if (map_) ::munmap(const_cast<uint8_t*>(map_), size_);
        if (fd_ > 0) ::close(fd_);
    }

    Input(const Input&) = delete;
    Input& operator=(const Input&) = delete;

    // Gives up to `max` messages at once, with their lengths. Returns how many it gave, 0 at the end.
    // The pointers are valid until the next call.
    size_t next_batch(const uint8_t** messages, uint16_t* lengths, size_t max) {
        size_t n = 0;
        if (map_) {
            while (n < max) {
                if (size_ - pos_ < 2) {
                    if (size_ != pos_) cut_short_ = true;
                    break;
                }
                const uint16_t length = itch::be16(map_ + pos_);
                if (size_ - pos_ - 2 < length) {
                    cut_short_ = true;
                    break;
                }
                messages[n] = map_ + pos_ + 2;
                lengths[n++] = length;
                pos_ += 2u + length;
            }
            return n;
        }
        while (n < max) {
            const size_t have = end_ - pos_;
            const size_t need = have < 2 ? 2 : 2u + itch::be16(buffer_.data() + pos_);
            if (have < need) {
                // Reading more moves the buffer. So first hand out the messages that are complete.
                if (n > 0) break;
                if (!fill(need)) {
                    if (end_ != pos_) cut_short_ = true;
                    break;
                }
                continue;
            }
            messages[n] = buffer_.data() + pos_ + 2;
            lengths[n++] = static_cast<uint16_t>(need - 2);
            pos_ += need;
            read_so_far_ += need;
        }
        return n;
    }

    // Gives the next message and its length. Returns nullptr at the end of the input.
    const uint8_t* next(uint16_t& length) {
        const uint8_t* message = nullptr;
        return next_batch(&message, &length, 1) == 1 ? message : nullptr;
    }

    uint64_t bytes() const { return map_ ? pos_ : read_so_far_; }
    bool cut_short() const { return cut_short_; }  // the input ended in the middle of a message
    bool failed() const { return failed_; }        // a read from a pipe gave an error
    bool mapped() const { return map_ != nullptr; }

private:
    // Moves the unread bytes to the front of the buffer and reads more behind them.
    bool fill(size_t need) {
        std::memmove(buffer_.data(), buffer_.data() + pos_, end_ - pos_);
        end_ -= pos_;
        pos_ = 0;
        while (end_ < buffer_.size() && !at_end_) {
            const ssize_t n = ::read(fd_, buffer_.data() + end_, buffer_.size() - end_);
            if (n < 0 && errno == EINTR) continue;
            if (n < 0) failed_ = true;  // an error is not the end of the day
            if (n <= 0) at_end_ = true;
            else end_ += static_cast<size_t>(n);
        }
        return end_ >= need;
    }

    int fd_ = -1;
    const uint8_t* map_ = nullptr;
    size_t size_ = 0;
    size_t pos_ = 0;
    std::vector<uint8_t> buffer_;
    size_t end_ = 0;
    uint64_t read_so_far_ = 0;
    bool at_end_ = false;
    bool cut_short_ = false;
    bool failed_ = false;
};
