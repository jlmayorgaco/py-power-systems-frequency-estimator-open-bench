#pragma once

#include <cmath>
#include <limits>

namespace ofb337 {
namespace detail {

inline double quiet_nan() noexcept {
    return std::numeric_limits<double>::quiet_NaN();
}

inline bool orthogonalize(double* q, int rows) noexcept {
    double norm0 = 0.0;
    for (int r = 0; r < rows; ++r) norm0 += q[2 * r] * q[2 * r];
    if (!(std::isfinite(norm0) && norm0 >= 1e-26)) return false;
    const double inv0 = 1.0 / std::sqrt(norm0);
    for (int r = 0; r < rows; ++r) q[2 * r] *= inv0;

    double cross = 0.0;
    for (int r = 0; r < rows; ++r) cross += q[2 * r] * q[2 * r + 1];
    for (int r = 0; r < rows; ++r) q[2 * r + 1] -= cross * q[2 * r];
    double norm1 = 0.0;
    for (int r = 0; r < rows; ++r) norm1 += q[2 * r + 1] * q[2 * r + 1];
    if (!(std::isfinite(norm1) && norm1 >= 1e-26)) return false;
    const double inv1 = 1.0 / std::sqrt(norm1);
    for (int r = 0; r < rows; ++r) q[2 * r + 1] *= inv1;
    return true;
}

inline bool weak_excitation(const double* v, int count) noexcept {
    double peak = 0.0;
    for (int i = 0; i < count; ++i) {
        if (!std::isfinite(v[i]) || std::abs(v[i]) > 1e100) return true;
        peak = std::fmax(peak, std::abs(v[i]));
    }
    if (peak < 1e-100) return true;
    const double limit = 1e-5 * peak;
    int flat = 0;
    for (int i = 0; i < count - 4; ++i) {
        const double d = (v[i] + v[i + 4]) + 6.0 * v[i + 2]
                       - 4.0 * (v[i + 1] + v[i + 3]);
        if (std::abs(d) <= limit) ++flat;
    }
    return 2 * flat >= count - 4;
}

inline double pole_frequency(double a00, double a01, double a10, double a11,
                             double b00, double b01, double b10,
                             double b11) noexcept {
    const double den = b00 * b11 - b01 * b10;
    const double scale = b00 + b11;
    if (!(std::isfinite(den) && std::isfinite(scale)) ||
        den < 1e-6 * scale * scale) return quiet_nan();
    const double tr = (a00 * b11 + a11 * b00 - a01 * b10 - a10 * b01) / den;
    const double det = (a00 * a11 - a01 * a10) / den;
    const double disc = 4.0 * det - tr * tr;
    if (!(std::isfinite(tr) && std::isfinite(disc) && disc > 0.0)) return quiet_nan();
    const double hz = std::atan2(std::sqrt(disc), tr) *
                      (10000.0 / (2.0 * 3.14159265358979323846264338327950288));
    return hz > 40.0 && hz < 80.0 ? hz : quiet_nan();
}

}  // namespace detail

// v contains 250 Koopman or 167 ESPRIT samples, newest sample last.
inline double rank_two(const double* v, bool koopman, bool& fallback) noexcept {
    fallback = true;
    if (!v) return detail::quiet_nan();
    const int count = koopman ? 250 : 167;
    const int rows = count / 2;
    const int cols = koopman ? 125 : 85;
    if (detail::weak_excitation(v, count)) return detail::quiet_nan();

    // Cache the input once. Koopman uses the pinned deterministic dither ramp.
    double data[250];
    for (int i = 0; i < count; ++i) {
        data[i] = v[i] + (koopman
            ? 1e-9 * (static_cast<double>(i) / 250.0 - 0.5) : 0.0);
    }

    double q[125 * 2]{};
    for (int r = 0; r < rows; ++r) {
        q[2 * r] = data[r];
        q[2 * r + 1] = data[r + cols / 2];
    }
    if (!detail::orthogonalize(q, rows)) return detail::quiet_nan();

    double energy = 0.0;
    for (int r = 0; r < rows; ++r) {
        for (int j = 0; j < cols; ++j) {
            const double x = data[r + j];
            energy += x * x;
        }
    }
    if (!(std::isfinite(energy) && energy > 0.0)) return detail::quiet_nan();

    double projected[125 * 2];
    double step[125 * 2];
    for (int iteration = 0; iteration < 16; ++iteration) {
        // Interleaved two-column outer products: projected = X^T Q.
        for (int j = 0; j < cols; ++j) {
            double s0 = 0.0, s1 = 0.0;
            for (int r = 0; r < rows; ++r) {
                const double x = data[r + j];
                s0 += x * q[2 * r];
                s1 += x * q[2 * r + 1];
            }
            projected[2 * j] = s0;
            projected[2 * j + 1] = s1;
        }

        // One matrix traversal computes both columns of X (X^T Q).
        for (int r = 0; r < rows; ++r) {
            double s0 = 0.0, s1 = 0.0;
            for (int j = 0; j < cols; ++j) {
                const double x = data[r + j];
                s0 += x * projected[2 * j];
                s1 += x * projected[2 * j + 1];
            }
            step[2 * r] = s0;
            step[2 * r + 1] = s1;
        }

        double a00 = 0.0, a01 = 0.0, a10 = 0.0, a11 = 0.0;
        for (int r = 0; r < rows; ++r) {
            a00 += q[2 * r] * step[2 * r];
            a01 += q[2 * r] * step[2 * r + 1];
            a10 += q[2 * r + 1] * step[2 * r];
            a11 += q[2 * r + 1] * step[2 * r + 1];
        }
        const double low = 0.5 * (a00 + a11 -
                                  std::hypot(a00 - a11, a01 + a10));
        const double gap = low - std::fmax(0.0, energy - a00 - a11);
        if (!(std::isfinite(gap) && gap > 1e-8 * energy)) return detail::quiet_nan();

        // Residual norm without materializing a third n-by-2 buffer.
        double residual_norm = 0.0;
        for (int r = 0; r < rows; ++r) {
            const double e0 = step[2 * r] - q[2 * r] * a00 - q[2 * r + 1] * a10;
            const double e1 = step[2 * r + 1] - q[2 * r] * a01 - q[2 * r + 1] * a11;
            residual_norm += e0 * e0 + e1 * e1;
        }

        if (residual_norm <= (5e-14 * gap) * (5e-14 * gap)) {
            double l00 = 0.0, l01 = 0.0, l10 = 0.0, l11 = 0.0;
            double b00 = 0.0, b01 = 0.0, b10 = 0.0, b11 = 0.0;
            if (koopman) {
                // C=Y^T Q; B=X^T Q; reduced map is C^T B (B^T B)^-1.
                for (int j = 0; j < cols; ++j) {
                    double c0 = 0.0, c1 = 0.0;
                    for (int r = 0; r < rows; ++r) {
                        const double y = data[r + j + 1];
                        c0 += y * q[2 * r];
                        c1 += y * q[2 * r + 1];
                    }
                    const double x0 = projected[2 * j];
                    const double x1 = projected[2 * j + 1];
                    b00 += x0 * x0; b01 += x0 * x1;
                    b10 += x1 * x0; b11 += x1 * x1;
                    l00 += c0 * x0; l01 += c0 * x1;
                    l10 += c1 * x0; l11 += c1 * x1;
                }
            } else {
                for (int r = 0; r < rows - 1; ++r) {
                    const double u0 = q[2 * r], u1 = q[2 * r + 1];
                    const double w0 = q[2 * (r + 1)], w1 = q[2 * (r + 1) + 1];
                    b00 += u0 * u0; b01 += u0 * u1;
                    b10 += u1 * u0; b11 += u1 * u1;
                    l00 += u0 * w0; l01 += u0 * w1;
                    l10 += u1 * w0; l11 += u1 * w1;
                }
            }
            const double den = b00 * b11 - b01 * b10;
            const double scale = b00 + b11;
            if (!(std::isfinite(den) && den >= 1e-6 * scale * scale)) {
                return detail::quiet_nan();
            }
            fallback = false;
            return detail::pole_frequency(l00, l01, l10, l11,
                                          b00, b01, b10, b11);
        }

        for (int i = 0; i < rows * 2; ++i) q[i] = step[i];
        if (!detail::orthogonalize(q, rows)) return detail::quiet_nan();
    }
    return detail::quiet_nan();
}

// u is row-major n by 4; its first two columns are orthonormal eigenvectors.
// Koopman v is already dithered, matching the caller's full eigensolver input.
inline double rank_two_basis(const double* v, bool koopman,
                             const double* u) noexcept {
    if (!v || !u) return detail::quiet_nan();
    const int rows = koopman ? 125 : 83;
    const int cols = koopman ? 125 : 84;
    double l00 = 0.0, l01 = 0.0, l10 = 0.0, l11 = 0.0;
    double b00 = 0.0, b01 = 0.0, b10 = 0.0, b11 = 0.0;
    if (koopman) {
        double xq[125 * 2]{}, yq[125 * 2]{};
        for (int j = 0; j < cols; ++j) {
            for (int r = 0; r < rows; ++r) {
                const double x = v[r + j], y = v[r + j + 1];
                xq[2 * j] += x * u[4 * r];
                xq[2 * j + 1] += x * u[4 * r + 1];
                yq[2 * j] += y * u[4 * r];
                yq[2 * j + 1] += y * u[4 * r + 1];
            }
        }
        for (int j = 0; j < cols; ++j) {
            const double x0 = xq[2 * j], x1 = xq[2 * j + 1];
            b00 += x0 * x0; b01 += x0 * x1;
            b10 += x1 * x0; b11 += x1 * x1;
            l00 += yq[2 * j] * x0; l01 += yq[2 * j] * x1;
            l10 += yq[2 * j + 1] * x0; l11 += yq[2 * j + 1] * x1;
        }
    } else {
        for (int r = 0; r < rows - 1; ++r) {
            const double a = u[4 * r], b = u[4 * r + 1];
            const double c = u[4 * (r + 1)], d = u[4 * (r + 1) + 1];
            b00 += a * a; b01 += a * b;
            b10 += b * a; b11 += b * b;
            l00 += a * c; l01 += a * d;
            l10 += b * c; l11 += b * d;
        }
    }
    return detail::pole_frequency(l00, l01, l10, l11,
                                  b00, b01, b10, b11);
}

}  // namespace ofb337
