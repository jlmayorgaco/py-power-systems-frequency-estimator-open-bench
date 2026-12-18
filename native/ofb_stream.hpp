// Opt-in wire ABI 2, strict f64, fixed 10 kHz. Included by ofb_kernels.cpp.
// Callers own disjoint aligned buffers. Opaque state belongs to a single stream.
#include <string.h>

namespace stream_v2 {
constexpr uint32_t magic = 0x4f464202;
constexpr uint32_t max_block = 65536;
constexpr double fs = 10000.0;
struct State {
    uint32_t tag, method;
    uint64_t count;
    double origin, hz, x[5], previous, last;
    double phase, omega, amplitude, p00, p01, p10, p11;
    uint32_t seen, measured;
};
static_assert(sizeof(State) <= 256, "state envelope too small");

static uint8_t crossing(State &s, bool &valid) {
    if (s.count < 4) return 0;
    double total = 0, correction = 0;
    for (int j = 0; j < 5; ++j) {
        const double v = s.x[j], t = total + v;
        correction += fabs(total) >= fabs(v) ? (total - t) + v : (v - t) + total;
        total = t;
    }
    const double v = (total + correction) / 5;
    const uint64_t i = s.count - 4;
    uint8_t code = 0;
    if (i && (v >= 0) != (s.previous >= 0)) {
        const double den = fabs(s.previous) + fabs(v);
        const double cross = (i - 1) + (den > 1e-9 ? fabs(s.previous) / den : 0.5);
        if (s.seen && cross - s.last > 1e-9) {
            const double candidate = fs / (2.0 * (cross - s.last));
            code = 4;
            if (lo < candidate && candidate < hi) {
                s.hz = candidate;
                code = 1;
            }
        }
        s.seen = 1;
        s.last = cross;
    }
    s.previous = v;
    valid = s.seen && i + 1 > 43;
    return code;
}

static uint8_t energy(State &s, bool &valid) {
    if (s.count < 3) return 0;
    const double a=s.x[1], b=s.x[2], c=s.x[3], d=s.x[4];
    const double px = c*c - b*d, py=(c-b)*(c-b) - (b-a)*(d-c);
    uint8_t code = 2;
    double candidate = s.hz;
    if (fabs(px) > 1e-10 && py >= 0) {
        code = 3;
        const double arg = 1 - py/(2*px);
        if (arg >= -1 && arg <= 1) {
            code = 4;
            const double raw = acos(arg)/(tau/fs);
            if (raw >= 10 && raw <= 120) {
                candidate = raw;
                s.measured = 1;
                code = 1;
            }
        }
    }
    s.hz = 0.99*s.hz + 0.01*candidate;
    valid = s.measured != 0;
    return code;
}

static uint8_t ekf(State &s, bool &valid) {
    constexpr double dt = 1.0/fs, r=0.01, q_omega=1.0;
    double &phase=s.phase, &omega=s.omega, &amplitude=s.amplitude;
    double &p00=s.p00, &p01=s.p01, &p10=s.p10, &p11=s.p11;
    const double predicted = phase + omega * dt;
    const double t00 = p00 + dt * p10;
    const double t01 = p01 + dt * p11;
    const double a = bounded_cov(t00 + t01 * dt);
    const double b = bounded_cov(t01);
    const double c = bounded_cov(p10 + dt * p11);
    const double d = bounded_cov(p11 + q_omega * q_omega);
    const double innovation = s.x[4] - amplitude * sin(predicted);
    const double h = amplitude * cos(predicted);
    const double residual = (h * a) * h + r;
    const double k0 = (a * h) / residual;
    const double k1 = (c * h) / residual;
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

    amplitude += 0.01 * (fabs(s.x[4]) * sqrt(2.0) - amplitude);
    if (amplitude < 1e-3) amplitude = 1e-3;
    s.hz = omega/tau;
    valid = s.count + 1 > 333 && lo <= s.hz && s.hz <= hi;
    return 1;
}
}  // namespace stream_v2

OFB_API uint32_t ofb_stream_version() { return 2; }

OFB_API int ofb_stream_init(void *state, uint32_t size, uint32_t method, double origin) {
    if (!state || size != 256 || method < 1 || method > 3 ||
        !isfinite(origin) || fabs(origin) > 1e9) return 1;
    stream_v2::State s{};
    s.tag = stream_v2::magic;
    s.method = method;
    s.hz = nominal;
    s.origin = origin;
    s.omega = tau * nominal;
    s.amplitude = 1;
    s.p00 = s.p11 = 10;
    memset(state, 0, size);
    memcpy(state, &s, sizeof(s));
    return 0;
}

OFB_API int ofb_stream_push(void *state, uint32_t size, const double *v, uint32_t n,
                            double *hz, double *times, uint8_t *valid, uint8_t *codes) {
    using namespace stream_v2;
    if (!state || size != 256 || n > max_block ||
        (n && (!v || !hz || !times || !valid || !codes))) return 1;
    State s{};
    memcpy(&s, state, sizeof(s));
    if (s.tag != magic || !s.method || s.method > 3 || s.count > (1ULL << 40) - n) return 2;
    for (uint32_t i=0; i<n; ++i)
        if (!isfinite(v[i]) || fabs(v[i]) > 1e6) return 3;
    for (uint32_t i=0; i<n; ++i, ++s.count) {
        for (int j=0; j<4; ++j) s.x[j]=s.x[j+1];
        s.x[4] = v[i];
        bool ok = false;
        codes[i] = s.method == 1 ? crossing(s,ok) : s.method == 2 ? ekf(s,ok) : energy(s,ok);
        times[i] = s.origin + static_cast<double>(s.count)/fs;
        hz[i] = s.hz;
        valid[i] = ok;
    }
    memcpy(state, &s, sizeof(s));
    return 0;
}

// Independent window terms for optional SIMD scoring; reduction stays in index order.
OFB_API int ofb_terms(const double *y, const double *truth, double *out, uint32_t n) {
    if (n > stream_v2::max_block || (n && (!y || !truth || !out))) return 1;
    for (uint32_t i=0; i<n; ++i) {
        const double diff=y[i]-truth[i];
        out[i] = diff*diff;
    }
    return 0;
}

#ifdef __EMSCRIPTEN__
// One instance per worker. Only this bounded exchange space crosses the wire.
alignas(16) static uint8_t wire_space[256 + 26 * stream_v2::max_block];
OFB_API uint8_t *ofb_wire() { return wire_space; }
#endif
