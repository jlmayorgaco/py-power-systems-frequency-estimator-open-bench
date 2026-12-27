#include "hankel337.hpp"
#include "prony_poles.hpp"
#include "rank_two.hpp"
#include <cstdint>

#ifdef _WIN32
#define OFB_EXPORT extern "C" __declspec(dllexport)
#else
#define OFB_EXPORT extern "C" __attribute__((visibility("default")))
#endif

namespace ofb337 {
constexpr double missing = std::numeric_limits<double>::quiet_NaN();

double prony(const double* v, unsigned char& flag, double* radius = nullptr) noexcept {
    // The shift-invariance fit is homogeneous. Rescale exceptionally small
    // inputs by an exact power of two before squaring them in the Gram matrix.
    double peak = 0;
    for (int i = 0; i < 333; ++i) peak = std::max(peak, std::abs(v[i]));
    const bool weak = detail::weak_excitation(v, 333);
    double scaled[333];
    if (peak > 0 && peak < 1e-40) {
        const int exponent = std::ilogb(peak);
        for (int i = 0; i < 333; ++i) scaled[i] = std::scalbn(v[i], -exponent);
        v = scaled;
    }
    if (radius) *radius = peak == 0 ? 0.0 : -1.0;
    double u[166*4] = {};
    Hankel h(v, 166, 168);
    const int p = h.basis<4>(u);
    flag = 1;
    if (!p) {
        flag = 3;
        return missing;
    }
    if (p == 4 && h.ambiguous()) {
        flag = 4;
        return missing;
    }
    double f = prony_poles(u, 166, p, radius);
    if (p > 2 && !(std::abs(f - prony_poles(u, 166, 2)) < 0.0001)) {
        flag = 2;
        h.refine(u, p);
        f = prony_poles(u, 166, p, radius);
    }
    if (weak) flag = 3;
    if (radius && !std::isfinite(*radius)) *radius = -1.0;
    return f;
}

double shifted(const double* v, bool koopman, unsigned char& flag) noexcept {
    bool fallback = false;
    double hz = rank_two(v, koopman, fallback);
    flag = 1;
    if (!fallback) return hz;
    flag = (!koopman && detail::weak_excitation(v, 167)) ? 3 : 2;
    double dither[250];
    if (koopman) {
        for (int i = 0; i < 250; ++i)
            dither[i] = v[i] + 1e-9*(i/250.0-0.5);
        v = dither;
    }
    double u[125*4] = {};
    Hankel h(v, koopman ? 125 : 83, koopman ? 125 : 85);
    if (!h.basis<2>(u)) return missing;
    return rank_two_basis(v, koopman, u);
}
}  // namespace ofb337

OFB_EXPORT int ofb_subspace_version() noexcept { return 1; }

// The caller supplies N-1 preceding observations (left padded with zeros at
// startup), the absolute clock and the last output. No hidden global state.
// flags: 0 held/skipped, 1 regular, 2 spectral refinement or dense fallback,
// 3 weak excitation (historical replay rechecks P03), 4 unidentifiable cut.
OFB_EXPORT int ofb_subspace_run(unsigned method, const double* data, unsigned length,
                                unsigned offset, double held, double* output,
                                unsigned count, unsigned char* flags) noexcept {
    if (method > 2 || !data || !output || !flags || count > 8001 ||
        !count || offset > 8001 - count || std::isinf(held)) return 1;
    const unsigned n = method == 0 ? 333 : method == 1 ? 250 : 167;
    if (length != n-1+count) return 2;
    for (unsigned i = 0; i < length; ++i)
        if (!std::isfinite(data[i]) || std::abs(data[i]) > 1e50 ||
            (i+offset < n-1 && data[i] != 0)) return 3;
    if (!offset) held = ofb337::missing;
    for (unsigned j = 0; j < count; ++j) {
        const unsigned t = offset + j;
        flags[j] = 0;
        if (!method && t+1 >= n && (t+1)%10 == 0) {
            held = ofb337::prony(data+j, flags[j]);
        } else if ((method == 1 && t%10 == 0 && std::abs(data[j+n-1]) > 1e-3) ||
                   (method == 2 && t+1 >= n && (t+1)%10 == 0 &&
                    std::abs(data[j+n-1]) > 1e-4)) {
            const double hz = ofb337::shifted(data+j, method == 1, flags[j]);
            if (40 < hz && hz < 80) held = hz;
        }
        output[j] = held;
    }
    return 0;
}
