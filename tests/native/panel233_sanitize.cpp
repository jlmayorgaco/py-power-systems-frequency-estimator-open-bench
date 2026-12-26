#include "../../native/panel233.hpp"

#include <cmath>
#include <limits>

int main() {
    constexpr int n = 337;
    constexpr int window = 333;
    double signal[n] = {};
    double output[n] = {};
    double ipdft[4 + 6 * window] = {};
    ipdft[0] = window;
    ipdft[1] = 2.0;
    ipdft[2] = 10000.0 / window;
    ipdft[3] = 60.0;
    if (ofb_panel233_version() != 1) return 1;
    if (ofb_panel233_run(1, signal, n, ipdft, 4 + 6 * window, output, n) != 0) return 2;
    if (output[0] != 60.0 || output[n - 1] != 60.0) return 3;
    if (ofb_panel233_run(1, signal, 0, ipdft, 4 + 6 * window, output, 0) != 0) return 4;

    double tft[2 + 4 * window] = {};
    tft[0] = window;
    tft[1] = 2.0 * 3.14159265358979323846 * 60.0;
    if (ofb_panel233_run(2, signal, n, tft, 2 + 4 * window, output, n) != 0) return 5;
    if (!std::isfinite(output[n - 1])) return 6;

    signal[17] = std::numeric_limits<double>::quiet_NaN();
    for (int i = 0; i < n; ++i) output[i] = -9.0;
    if (ofb_panel233_run(1, signal, n, ipdft, 4 + 6 * window, output, n) != -3) return 7;
    if (output[0] != -9.0 || output[n - 1] != -9.0) return 8;
    if (ofb_panel233_run(1, signal, n, ipdft, 4 + 6 * window, output, n - 1) != -1) return 9;
    return 0;
}
