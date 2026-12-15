// Diagnostic only. Same recurrences as native/ofb_kernels.cpp, one lane per seed.
#pragma OPENCL EXTENSION cl_khr_fp64 : enable
#pragma OPENCL FP_CONTRACT OFF

__constant double tau = 6.283185307179586476925286766559;
__constant double nominal = 60.0;
__constant double lo = 40.0;
__constant double hi = 80.0;

static inline double bounded(double x, double low, double high) {
    return x < low ? low : (x > high ? high : x);
}

static inline double bounded_cov(double x) {
    return bounded(x, -1e8, 1e8);
}

__kernel void ekf(__global const double *v, __global double *y, __global uchar *valid,
                  uint n, double fs, double q_omega, double r) {
    const double dt = 1.0 / fs;
    const double delay = floor(2.0 * fs / nominal);
    double phase = 0, omega = tau * nominal, amplitude = 1.0;
    double p00 = 10, p01 = 0, p10 = 0, p11 = 10;
    for (size_t i = 0; i < n; ++i) {
        const size_t idx = i * get_global_size(0) + get_global_id(0);
        const double predicted = phase + omega * dt;
        const double t00 = p00 + dt * p10;
        const double t01 = p01 + dt * p11;
        const double a = bounded_cov(t00 + t01 * dt);
        const double b = bounded_cov(t01);
        const double c = bounded_cov(p10 + dt * p11);
        const double d = bounded_cov(p11 + q_omega * q_omega);
        const double innovation = v[idx] - amplitude * sin(predicted);
        const double h = amplitude * cos(predicted);
        const double s = (h * a) * h + r;
        const double k0 = (a * h) / s;
        const double k1 = (c * h) / s;
        phase = fmod(predicted + k0 * innovation, tau);
        if (phase < 0) phase += tau;
        omega = bounded(omega + k1 * innovation, tau * (lo * 0.5), tau * (hi * 2.0));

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

        amplitude += 0.01 * (fabs(v[idx]) * sqrt(2.0) - amplitude);
        if (amplitude < 1e-3) amplitude = 1e-3;
        y[idx] = omega / tau;
        valid[idx] = i + 1 > delay && isfinite(y[idx]) && lo <= y[idx] && y[idx] <= hi;
    }
}
