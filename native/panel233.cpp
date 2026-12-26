#define OFB_PANEL233_BUILD
#include "panel233.hpp"

#include <cmath>
#include <cstddef>
#include <cstring>

namespace {
constexpr int kWindow = 333;
constexpr int kIpdftConfig = 4 + 6 * kWindow;
constexpr int kTftConfig = 2 + 4 * kWindow;
constexpr double kNominal = 60.0;
constexpr double kPi = 3.141592653589793238462643383279502884;
constexpr int kBatch = 4;

bool close_to(double a, double b) {
    return std::isfinite(a) && std::abs(a - b) <= 1e-12 * (1.0 + std::abs(b));
}

bool finite_array(const double* values, int count) {
    for (int i = 0; i < count; ++i) if (!std::isfinite(values[i])) return false;
    return true;
}
}

extern "C" int ofb_panel233_version(void) { return 1; }

extern "C" int ofb_panel233_run(int method, const double* v, int n,
                                const double* config, int config_n,
                                double* hz, int out_n) {
    if (n < 0 || n > 8001 || out_n != n || (n > 0 && (v == nullptr || hz == nullptr)) ||
        config == nullptr || (method != 1 && method != 2)) return -1;
    if (n > 0 && !finite_array(v, n)) return -3;

    // Pad once instead of an index/branch per tap. Extra zeros let the final
    // vector read four in-bounds samples even when only one result is kept.
    alignas(32) double padded[8001 + kWindow - 1 + kBatch - 1];
    std::memset(padded, 0, (kWindow - 1) * sizeof(double));
    if (n) std::memcpy(padded + kWindow - 1, v, n * sizeof(double));
    std::memset(padded + kWindow - 1 + n, 0, (kBatch - 1) * sizeof(double));

    if (method == 1) {
        if (config_n != kIpdftConfig || !close_to(config[0], kWindow) ||
            !close_to(config[1], 2.0) || !close_to(config[2], 10000.0 / kWindow) ||
            !close_to(config[3], kNominal)) return -2;
        const double* br = config + 4;
        const double* bi = br + 3 * kWindow;
        if (!finite_array(config + 4, 6 * kWindow)) return -3;
        for (int base = 0; base < n;) {
            const int lanes = (n - base < kBatch) ? n - base : kBatch;
            double re[3][kBatch] = {}, im[3][kBatch] = {};
            // Tap-major order preserves each scalar reference accumulation order;
            // each tap's adjacent samples feed independent output lanes.
            for (int m = 0; m < kWindow; ++m) {
                for (int row = 0; row < 3; ++row) {
                    for (int lane = 0; lane < kBatch; ++lane) {
                        const double sample = padded[base + m + lane];
                        re[row][lane] += sample * br[row * kWindow + m];
                        im[row][lane] += sample * bi[row * kWindow + m];
                    }
                }
            }
            for (int lane = 0; lane < lanes; ++lane) {
                const int i = base + lane;
                double estimate = i == 0 ? kNominal : hz[i - 1];
                if (i >= kWindow - 1) {
                    const double a = std::hypot(re[0][lane], im[0][lane]);
                    const double b = std::hypot(re[1][lane], im[1][lane]);
                    const double c = std::hypot(re[2][lane], im[2][lane]);
                    const double denom = a + 2.0 * b + c;
                    if (denom >= 1e-10) {
                        double delta = 2.0 * (c - a) / denom;
                        if (delta > 3.0) delta = 3.0;
                        else if (delta < -3.0) delta = -3.0;
                        const double candidate = (2.0 + delta) * (10000.0 / kWindow);
                        if (candidate >= 40.0 && candidate <= 90.0) estimate = candidate;
                    }
                }
                hz[i] = estimate;
            }
            base += lanes;
        }
        return 0;
    }

    if (config_n != kTftConfig || !close_to(config[0], kWindow) ||
        !close_to(config[1], 2.0 * kPi * kNominal)) return -2;
    const double* h0r = config + 2;
    const double* h0i = h0r + kWindow;
    const double* h1r = h0i + kWindow;
    const double* h1i = h1r + kWindow;
    if (!finite_array(config + 2, 4 * kWindow)) return -3;
    const double two_pi = 2.0 * kPi;
    for (int base = 0; base < n;) {
        const int lanes = (n - base < kBatch) ? n - base : kBatch;
        double p0r[kBatch] = {}, p0i[kBatch] = {}, p1r[kBatch] = {}, p1i[kBatch] = {};
        // As above, tap-major traversal keeps left-to-right summation per output.
        for (int k = 0; k < kWindow; ++k) {
            for (int lane = 0; lane < kBatch; ++lane) {
                const double sample = padded[base + k + lane];
                p0r[lane] += sample * h0r[k];
                p0i[lane] += sample * h0i[k];
                p1r[lane] += sample * h1r[k];
                p1i[lane] += sample * h1i[k];
            }
        }
        for (int lane = 0; lane < lanes; ++lane) {
            const double mag_sq = p0r[lane] * p0r[lane] + p0i[lane] * p0i[lane];
            const double dw = mag_sq > 1e-12 ?
                (p1i[lane] * p0r[lane] - p1r[lane] * p0i[lane]) / mag_sq : 0.0;
            hz[base + lane] = (2.0 * kPi * kNominal + dw) / two_pi;
        }
        base += lanes;
    }
    return 0;
}
