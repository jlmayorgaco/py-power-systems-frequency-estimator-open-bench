#pragma once

#include <algorithm>
#include <cmath>
#include <complex>
#include <limits>

namespace ofb337 {

// u is row-major with a fixed four-double row stride. Its first p columns must
// be orthonormal (the basis returned by the upstream thin SVD).
inline double prony_poles(const double* u, int n, int p,
                          double* amplitude = nullptr) noexcept {
    using Complex = std::complex<double>;
    constexpr double kNaN = std::numeric_limits<double>::quiet_NaN();
    constexpr double kTwoPi = 6.283185307179586476925286766559;
    if (amplitude) *amplitude = kNaN;
    if (!u || n < 3 || n > 166 || p < 2 || p > 4 || n - 1 < p) return kNaN;
    for (int i = 0; i < n; ++i)
        for (int j = 0; j < p; ++j)
            if (!std::isfinite(u[4 * i + j])) return kNaN;

    // A^T A and A^T B for A=U[:-1], B=U[1:]. The symmetric Jacobi
    // eigensolver gives the same singular-value cutoff as rcond=1e-6.
    double gram[4][4]{}, eigvec[4][4]{};
    for (int a = 0; a < p; ++a) {
        eigvec[a][a] = 1.0;
        for (int b = 0; b < p; ++b)
            for (int i = 0; i < n - 1; ++i)
                gram[a][b] += u[4 * i + a] * u[4 * i + b];
    }
    for (int sweep = 0; sweep < 64; ++sweep) {
        int q = 0, r = 1;
        double largest = 0.0, scale = 0.0;
        for (int a = 0; a < p; ++a) {
            scale = std::max(scale, std::abs(gram[a][a]));
            for (int b = a + 1; b < p; ++b)
                if (std::abs(gram[a][b]) > largest) {
                    largest = std::abs(gram[a][b]); q = a; r = b;
                }
        }
        if (largest <= 2e-16 * std::max(1.0, scale)) break;
        const double tau = (gram[r][r] - gram[q][q]) / (2.0 * gram[q][r]);
        const double t = std::copysign(1.0, tau) /
                         (std::abs(tau) + std::sqrt(1.0 + tau * tau));
        const double c = 1.0 / std::sqrt(1.0 + t * t), s = t * c;
        const double aqq = gram[q][q], arr = gram[r][r], aqr = gram[q][r];
        gram[q][q] = aqq - t * aqr;
        gram[r][r] = arr + t * aqr;
        gram[q][r] = gram[r][q] = 0.0;
        for (int k = 0; k < p; ++k) if (k != q && k != r) {
            const double x = gram[k][q], y = gram[k][r];
            gram[k][q] = gram[q][k] = c * x - s * y;
            gram[k][r] = gram[r][k] = s * x + c * y;
        }
        for (int k = 0; k < p; ++k) {
            const double x = eigvec[k][q], y = eigvec[k][r];
            eigvec[k][q] = c * x - s * y;
            eigvec[k][r] = s * x + c * y;
        }
    }
    double largest_eigenvalue = 0.0;
    for (int k = 0; k < p; ++k)
        largest_eigenvalue = std::max(largest_eigenvalue, gram[k][k]);
    if (!(largest_eigenvalue > 0.0)) return kNaN;

    double cross[4][4]{}, z[4][4]{};
    for (int a = 0; a < p; ++a)
        for (int b = 0; b < p; ++b)
            for (int i = 0; i < n - 1; ++i)
                cross[a][b] += u[4 * i + a] * u[4 * (i + 1) + b];
    for (int a = 0; a < p; ++a) for (int b = 0; b < p; ++b)
        for (int k = 0; k < p; ++k) if (gram[k][k] > largest_eigenvalue * 1e-12) {
            double projected = 0.0;
            for (int j = 0; j < p; ++j) projected += eigvec[j][k] * cross[j][b];
            z[a][b] += eigvec[a][k] * projected / gram[k][k];
        }

    Complex h[4][4]{};
    for (int i = 0; i < p; ++i)
        for (int j = 0; j < p; ++j) h[i][j] = z[i][j];
    int active = p;
    Complex roots[4]{};
    int root_count = 0;
    for (int iteration = 0; iteration < 1200 && active > 2; ++iteration) {
        double bottom = 0.0, norm = 0.0;
        for (int j = 0; j < active - 1; ++j) bottom += std::norm(h[active - 1][j]);
        for (int i = 0; i < active; ++i) norm += std::norm(h[i][i]);
        if (std::sqrt(bottom) <= 8e-16 * (1.0 + std::sqrt(norm))) {
            roots[root_count++] = h[active - 1][active - 1];
            --active;
            continue;
        }

        const Complex a = h[active - 2][active - 2];
        const Complex b = h[active - 2][active - 1];
        const Complex c = h[active - 1][active - 2];
        const Complex d = h[active - 1][active - 1];
        const Complex disc = std::sqrt((a - d) * (a - d) + 4.0 * b * c);
        const Complex e1 = 0.5 * (a + d + disc), e2 = 0.5 * (a + d - disc);
        const Complex shift = std::abs(e1 - d) < std::abs(e2 - d) ? e1 : e2;

        // Householder QR of H-shift*I, then the similarity update RQ+shift*I.
        Complex rmat[4][4]{}, qmat[4][4]{}, reflect[3][4]{};
        double beta[3]{};
        for (int i = 0; i < active; ++i) qmat[i][i] = 1.0;
        for (int i = 0; i < active; ++i)
            for (int j = 0; j < active; ++j)
                rmat[i][j] = h[i][j] - (i == j ? shift : Complex(0.0));
        for (int k = 0; k < active - 1; ++k) {
            double xnorm = 0.0;
            for (int i = k; i < active; ++i) xnorm += std::norm(rmat[i][k]);
            xnorm = std::sqrt(xnorm);
            if (xnorm == 0.0) continue;
            const Complex phase = std::abs(rmat[k][k]) == 0.0
                                      ? Complex(1.0) : rmat[k][k] / std::abs(rmat[k][k]);
            Complex house[4]{};
            for (int i = k; i < active; ++i) house[i] = rmat[i][k];
            house[k] += phase * xnorm;
            double hnorm = 0.0;
            for (int i = k; i < active; ++i) hnorm += std::norm(house[i]);
            if (hnorm == 0.0) continue;
            beta[k] = 2.0 / hnorm;
            for (int i = k; i < active; ++i) reflect[k][i] = house[i];
            for (int j = k; j < active; ++j) {
                Complex dot = 0.0;
                for (int i = k; i < active; ++i) dot += std::conj(house[i]) * rmat[i][j];
                for (int i = k; i < active; ++i) rmat[i][j] -= beta[k] * house[i] * dot;
            }
        }
        for (int k = 0; k < active - 1; ++k) if (beta[k] != 0.0) {
            for (int i = 0; i < active; ++i) {
                Complex dot = 0.0;
                for (int j = k; j < active; ++j) dot += qmat[i][j] * reflect[k][j];
                for (int j = k; j < active; ++j)
                    qmat[i][j] -= beta[k] * dot * std::conj(reflect[k][j]);
            }
        }
        Complex next[4][4]{};
        for (int i = 0; i < active; ++i) for (int j = 0; j < active; ++j) {
            for (int k = 0; k < active; ++k) next[i][j] += rmat[i][k] * qmat[k][j];
            if (i == j) next[i][j] += shift;
        }
        for (int i = 0; i < active; ++i)
            for (int j = 0; j < active; ++j) h[i][j] = next[i][j];
    }
    if (active > 2) return kNaN;  // QR failed to deflate within its fixed budget.
    if (active == 2) {
        const Complex a = h[0][0], b = h[0][1], c = h[1][0], d = h[1][1];
        const Complex disc = std::sqrt((a - d) * (a - d) + 4.0 * b * c);
        roots[root_count++] = 0.5 * (a + d + disc);
        roots[root_count++] = 0.5 * (a + d - disc);
    } else if (active == 1) {
        roots[root_count++] = h[0][0];
    }
    double best = -1.0, frequency = kNaN;
    for (int i = 0; i < root_count; ++i) {
        const double mag = std::abs(roots[i]);
        const double phase = std::atan2(roots[i].imag(), roots[i].real());
        if (mag < 0.5 || mag > 1.5 || phase <= 0.0) continue;
        const double f = phase / (kTwoPi * 1e-4);
        if (f >= 10.0 && f <= 120.0 && mag > best) {
            best = mag; frequency = f;
        }
    }
    if (amplitude && best >= 0.0) *amplitude = best;
    return frequency;
}
}  // namespace ofb337
