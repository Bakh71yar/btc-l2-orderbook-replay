#include <limits>

// A negative control, never linked into the main test runner or engine. These
// volatile loads prevent a compile-time overflow warning/constant replacement.
int main() {
    volatile int maximum = std::numeric_limits<int>::max();
    volatile int increment = 1;
    volatile int overflow = maximum + increment;
    (void)overflow;
    return 0;
}
