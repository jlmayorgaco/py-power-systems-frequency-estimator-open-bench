// Batch kernels for the Q1 sample-wise methods, ABI 1. Each call starts a new trial.
// Input and output arrays contain n elements. No allocation, Python callbacks or shared state.
#include <math.h>
#include <stddef.h>
#include <stdint.h>

#ifdef _WIN32
#define OFB_API extern "C" __declspec(dllexport)
#else
#define OFB_API extern "C" __attribute__((visibility("default")))
#endif

namespace {
constexpr double tau = 6.283185307179586476925286766559;
constexpr double nominal = 60.0;
constexpr double lo = 40.0;
constexpr double hi = 80.0;

inline double clamp(double x, double low, double high) {
    return x < low ? low : (x > high ? high : x);
}

inline double bounded_cov(double x) {
    return clamp(x, -1e8, 1e8);
}

bool check_args(const double *v, size_t n, double fs, double *y, uint8_t *valid) {
    return v && y && valid && n && isfinite(fs) && fs > 0;
}
}  // namespace

OFB_API int ofb_abi_version() { return 1; }

// The reference counts both crossing directions and only counts full filter windows.
OFB_API int ofb_zero_crossing_v1(const double *v, size_t n, double fs, double *y,
                                  uint8_t *valid, size_t window, int compensated) {
    if (!check_args(v, n, fs, y, valid) || !window) return 1;
    const double delay = floor((window - 1) / 2.0 + fs / (4.0 * nominal));
    double last = 0, previous = 0, frequency = nominal;
    bool seen = false;
    for (size_t i = 0; i < n; ++i) {
        if (i + 1 < window) {
            y[i] = nominal;
            valid[i] = 0;
            continue;
        }
        // Python runtimes differ in their use of compensated summation for floats.
        double total = 0, correction = 0;
        for (size_t j = i + 1 - window; j <= i; ++j) {
            const double t = total + v[j];
            if (compensated) {
                correction += fabs(total) >= fabs(v[j]) ? (total - t) + v[j] : (v[j] - t) + total;
            }
            total = t;
        }
        const double value = (total + correction) / window;
        const size_t index = i + 1 - window;
        if (index > 0 && (value >= 0) != (previous >= 0)) {
            const double sum = fabs(previous) + fabs(value);
            const double crossing = (index - 1) + (sum > 1e-9 ? fabs(previous) / sum : 0.5);
            if (seen && crossing - last > 1e-9) {
                const double candidate = fs / (2.0 * (crossing - last));
                if (lo < candidate && candidate < hi) frequency = candidate;
            }
            seen = true;
            last = crossing;
        }
        previous = value;
        y[i] = frequency;
        valid[i] = seen && index + 1 > delay && frequency >= lo && frequency <= hi;
    }
    return 0;
}

// Two-state EKF_Freq. Keep the reference's prediction and Joseph covariance update
// order, including both off-diagonals, amplitude adaptation, phase wrap and clamps.
OFB_API int ofb_ekf_v1(const double *v, size_t n, double fs, double *y,
                       uint8_t *valid, double q_omega, double r) {
    if (!check_args(v, n, fs, y, valid) || !isfinite(q_omega) || q_omega < 0 ||
        !isfinite(r) || r <= 0) return 1;
    const double dt = 1.0 / fs;
    const double delay = floor(2.0 * fs / nominal);
    double phase = 0, omega = tau * nominal, amplitude = 1.0;
    double p00 = 10, p01 = 0, p10 = 0, p11 = 10;
    for (size_t i = 0; i < n; ++i) {
        const double predicted = phase + omega * dt;
        const double t00 = p00 + dt * p10;
        const double t01 = p01 + dt * p11;
        const double a = bounded_cov(t00 + t01 * dt);
        const double b = bounded_cov(t01);
        const double c = bounded_cov(p10 + dt * p11);
        const double d = bounded_cov(p11 + q_omega * q_omega);
        const double innovation = v[i] - amplitude * sin(predicted);
        const double h = amplitude * cos(predicted);
        const double s = (h * a) * h + r;
        const double k0 = (a * h) / s;
        const double k1 = (c * h) / s;
        // Most updates already lie in the principal interval. fmod(x, tau)
        // returns x there, so avoid the library call and retain the original
        // reduction for negative, large or nonfinite values.
        const double corrected = predicted + k0 * innovation;
        phase = corrected >= 0 && corrected < tau ? corrected : fmod(corrected, tau);
        if (phase < 0) phase += tau;
        omega = clamp(omega + k1 * innovation, tau * (lo * 0.5), tau * (hi * 2.0));

        const double m = 1.0 - k0 * h;
        const double u = -k1 * h;
        const double j00 = m * a;
        const double j01 = m * b;
        const double j10 = u * a + c;
        const double j11 = u * b + d;
        p00 = j00 * m + r * (k0 * k0);
        p01 = (j00 * u + j01) + r * (k0 * k1);
        p10 = j10 * m + r * (k1 * k0);
        p11 = (j10 * u + j11) + r * (k1 * k1);

        amplitude += 0.01 * (fabs(v[i]) * sqrt(2.0) - amplitude);
        if (amplitude < 1e-3) amplitude = 1e-3;
        y[i] = omega / tau;
        valid[i] = i + 1 > delay && isfinite(y[i]) && lo <= y[i] && y[i] <= hi;
    }
    return 0;
}

#include "ofb_stream.hpp"
