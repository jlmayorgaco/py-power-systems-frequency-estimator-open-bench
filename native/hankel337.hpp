#pragma once

#include <algorithm>
#include <cmath>
#include <limits>

// Fixed P03 dimensions. Work storage is private to a call (also in a Wasm
// worker). Upper triangle holds the active symmetric block and past reflectors.
namespace ofb337 {
class Hankel {
    static constexpr int stride = 168;
    static constexpr int capacity = 166;
    alignas(32) double a[capacity][stride];
    double d[capacity], e[capacity], lambda[4];
    const int n;
    const int m;
    const double* samples;

    // Adjacent windows on a diagonal share m-1 products. Rebuild each
    // diagonal from the input, never from an earlier reporting instant.
    double gram() noexcept {
        double trace = 0;
        for (int j = 0; j < n; ++j) {
            double sum = 0, correction = 0;
            for (int k = 0; k < m; ++k) {
                const double change = samples[k] * samples[k+j] - correction;
                const double next = sum + change;
                correction = (next - sum) - change;
                sum = next;
            }
            a[0][j] = sum;
        }
        trace = a[0][0];
        for (int i = 1; i < n; ++i) {
            const double lo = samples[i-1], hi = samples[i+m-1];
            for (int j = i; j < n; ++j)
                a[i][j] = a[i-1][j-1] + (hi*samples[j+m-1] - lo*samples[j-1]);
            trace += a[i][i];
        }
        return trace;
    }

    // With ||v||^2 = 2, P = I-vv' is a reflector. Apply P A P using one
    // symmetric multiply and a rank-two update, leaving v in the old row.
    void reduce() noexcept {
        alignas(32) double w[stride];
        for (int k = 0; k < n-1; ++k) {
            d[k] = a[k][k];
            double* v = a[k];
            double norm = 0;
            for (int i = k+1; i < n; ++i) norm += v[i]*v[i];
            e[k] = -std::copysign(std::sqrt(norm), v[k+1]);
            if (norm == 0) continue;
            const double scale = 1 / std::sqrt(norm - e[k]*v[k+1]);
            v[k+1] -= e[k];
            for (int i = k+1; i < n; ++i) {
                v[i] *= scale;
                w[i] = 0;
            }
            for (int i = k+1; i < n; ++i) {
                const double* row = a[i];
                const double x = v[i];
                double acc[4] = {};
                int j = i+1;
                for (; j+3 < n; j+=4) {
                    for (int b = 0; b < 4; ++b) {
                        acc[b] += row[j+b] * v[j+b];
                        w[j+b] += row[j+b] * x;
                    }
                }
                double dot = (acc[0]+acc[1])+(acc[2]+acc[3]);
                for (; j < n; ++j) {
                    dot += row[j] * v[j];
                    w[j] += row[j] * x;
                }
                w[i] += dot + row[i]*x;
            }
            double half = 0;
            for (int i = k+1; i < n; ++i) half += w[i]*v[i];
            for (int i = k+1; i < n; ++i) w[i] -= (0.5*half)*v[i];
            for (int i = k+1; i < n; ++i) {
                const double x = v[i], y = w[i];
                double* row = a[i];
                for (int j = i; j < n; ++j) row[j] -= x*w[j] + y*v[j];
            }
        }
        d[n-1] = a[n-1][n-1];
        e[n-1] = 0;
    }

    // Sturm counts for all requested poles at once. Trace is an upper bound
    // for a positive semidefinite Gram matrix. Never form all n eigenvectors.
    template<int P>
    void bisect(double trace) noexcept {
        double lo[P] = {}, hi[P], square[capacity];
        for (int j = 0; j < P; ++j) hi[j] = trace * (1+1e-12);
        for (int i = 0; i < n; ++i) square[i] = e[i]*e[i];
        for (int pass = 0; pass < 57; ++pass) {
            double x[P], c[P] = {};
            int count[P] = {};
            for (int j = 0; j < P; ++j) x[j] = (lo[j]+hi[j])*0.5;
            for (int i = 0; i < n; ++i) {
                for (int j = 0; j < P; ++j) {
                    const double pivot = (d[i]-x[j])-c[j];
                    count[j] += pivot > 0;
                    c[j] = square[i] / (pivot == 0 ? -1e-100 : pivot);
                }
            }
            for (int j = 0; j < P; ++j) {
                if (count[j] > j) lo[j] = x[j];
                else hi[j] = x[j];
            }
        }
        for (int j = 0; j < P; ++j) lambda[j] = (lo[j]+hi[j])*0.5;
    }

    void reflect(double* x, bool reverse) const noexcept {
        for (int step = 0; step < n-1; ++step) {
            int k = reverse ? n-2-step : step;
            double dot = 0;
            for (int i = k+1; i < n; ++i) dot += a[k][i]*x[i];
            for (int i = k+1; i < n; ++i) x[i] -= dot*a[k][i];
        }
    }

    void inverse(double* x, double shift) const noexcept {
        double denom[capacity];
        double y = d[0]-shift;
        for (int i = 0; i < n; ++i) {
            denom[i] = 1 / (y == 0 ? 1e-100 : y);
            if (i+1 < n) {
                const double f = e[i]*denom[i];
                x[i+1] -= f*x[i];
                y = (d[i+1]-shift)-f*e[i];
            }
        }
        double prev = 0;
        for (int i = n-1; i >= 0; --i) {
            prev = (x[i] - e[i]*prev)*denom[i];
            x[i] = prev;
        }
    }

    bool orthogonal(double* x, const double* u, int cols) const noexcept {
        for (int j = 0; j < cols; ++j) {
            double dot = 0;
            for (int i = 0; i < n; ++i) dot += x[i]*u[4*i+j];
            for (int i = 0; i < n; ++i) x[i] -= dot*u[4*i+j];
        }
        double norm = 0;
        for (int i = 0; i < n; ++i) norm += x[i]*x[i];
        if (!(norm > 0) || !std::isfinite(norm)) return false;
        const double scale = 1/std::sqrt(norm);
        for (int i = 0; i < n; ++i) x[i] *= scale;
        return true;
    }

public:
    Hankel(const double* v, int rows, int columns) noexcept
        : n(rows), m(columns), samples(v) {}

    template<int P>
    int basis(double* u) noexcept {
        static_assert(P == 2 || P == 4);
        const double trace = gram();
        if (!(trace > 0) || !std::isfinite(trace)) return 0;
        reduce();
        bisect<P>(trace);
        int p = P;
        while (p > 2 && lambda[p-1] <= 1e-12*lambda[0]) --p;
        if (!(lambda[1] > 1e-16*lambda[0])) return 0;
        for (int j = 0; j < p; ++j) {
            double x[capacity];
            for (int i = 0; i < n; ++i)
                x[i] = ((i*37+j*71+11) % 101)-50.25;
            const double shift = lambda[j] + 2e-15*lambda[0];
            for (int k = 0; k < 2; ++k) {
                inverse(x, shift);
                if (!orthogonal(x, u, j)) return 0;
            }
            for (int i = 0; i < n; ++i) u[4*i+j] = x[i];
        }
        for (int j = 0; j < p; ++j) {
            double x[capacity];
            for (int i = 0; i < n; ++i) x[i] = u[4*i+j];
            reflect(x, true);
            for (int i = 0; i < n; ++i) u[4*i+j] = x[i];
        }
        return p;
    }

    // A cut through a cluster does not identify a unique fourth singular
    // vector. Count the modes just below the cut with the same Sturm test.
    bool ambiguous() const noexcept {
        double c = 0;
        int above = 0;
        const double cut = lambda[3] - 1e-14*lambda[0];
        for (int i = 0; i < n; ++i) {
            const double pivot = (d[i]-cut)-c;
            above += pivot > 0;
            c = e[i]*e[i] / (pivot == 0 ? -1e-100 : pivot);
        }
        return above > 4;
    }

    // Residual correction on H itself, for weak modes where forming H H'
    // loses relative accuracy. Project out the requested subspace before
    // and after the shifted solve. This avoids amplifying its own roundoff.
    void refine(double* u, int p) const noexcept {
        for (int j = 2; j < p; ++j) {
            double x[capacity], right[stride] = {};
            for (int i = 0; i < n; ++i) {
                const double weight = u[4*i+j];
                for (int k = 0; k < m; ++k) right[k] += weight*samples[i+k];
            }
            for (int i = 0; i < n; ++i) {
                double dot = 0;
                for (int k = 0; k < m; ++k) dot += samples[i+k]*right[k];
                x[i] = lambda[j]*u[4*i+j] - dot;
            }
            for (int k = 0; k < p; ++k) {
                double dot = 0;
                for (int i = 0; i < n; ++i) dot += x[i]*u[4*i+k];
                for (int i = 0; i < n; ++i) x[i] -= dot*u[4*i+k];
            }
            reflect(x, false);
            inverse(x, lambda[j]+1e-14*lambda[0]);
            reflect(x, true);
            for (int k = 0; k < p; ++k) {
                double dot = 0;
                for (int i = 0; i < n; ++i) dot += x[i]*u[4*i+k];
                for (int i = 0; i < n; ++i) x[i] -= dot*u[4*i+k];
            }
            for (int i = 0; i < n; ++i) u[4*i+j] += x[i];
        }
    }
};
}  // namespace ofb337
