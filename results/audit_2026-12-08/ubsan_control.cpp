#include <limits>
int main(int argc, char**) {
    volatile int maximum = std::numeric_limits<int>::max();
    volatile int result = maximum + argc;
    (void)result;
    return 0;
}
