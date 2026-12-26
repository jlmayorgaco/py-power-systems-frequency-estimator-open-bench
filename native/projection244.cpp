// Strict f64 projection probe for #244. This is not an estimator ABI.
// Input for each item is 167 voltage samples followed by Q[83][2].
// The output holds X[85][2] = H^T Q followed by Y[83][2] = H X.
#if defined(OFB_THREADS)
#include <pthread.h>
#endif
#if defined(__wasm_simd128__)
#include <wasm_simd128.h>
#elif defined(OFB_AVX2)
#include <immintrin.h>
#endif

#if defined(_WIN32)
#define OFB_EXPORT __declspec(dllexport)
#else
#define OFB_EXPORT
#endif

namespace {
constexpr unsigned kInput = 167 + 166;
constexpr unsigned kOutput = 170 + 166;

template <unsigned Rows, unsigned Terms>
void project(const double* v, const double* q, double* out) {
    unsigned row = 0;
#if defined(OFB_AVX2)
    // Two rows times two columns. Odd final rows take the scalar path.
    for (; row + 1 < Rows; row += 2) {
        __m256d sum = _mm256_setzero_pd();
        for (unsigned j = 0; j < Terms; ++j) {
            __m256d w = _mm256_broadcast_pd(
                reinterpret_cast<const __m128d*>(q + 2 * j));
            const double a = v[row + j], b = v[row + j + 1];
            sum = _mm256_add_pd(sum, _mm256_mul_pd(_mm256_setr_pd(a, a, b, b), w));
        }
        _mm256_storeu_pd(out + 2 * row, sum);
    }
#endif
    for (; row < Rows; ++row) {
#if defined(__wasm_simd128__)
        v128_t sum = wasm_f64x2_splat(0);
        for (unsigned j = 0; j < Terms; ++j) {
            const v128_t w = wasm_v128_load(q + 2 * j);
            sum = wasm_f64x2_add(sum, wasm_f64x2_mul(wasm_f64x2_splat(v[row + j]), w));
        }
        wasm_v128_store(out + 2 * row, sum);
#else
        double a = 0, b = 0;
        for (unsigned j = 0; j < Terms; ++j) {
            a += v[row + j] * q[2 * j];
            b += v[row + j] * q[2 * j + 1];
        }
        out[2 * row] = a;
        out[2 * row + 1] = b;
#endif
    }
}

struct Job {
    const double* in;
    double* out;
    unsigned first, end;
};

void* work(void* arg) {
    const Job& job = *static_cast<Job*>(arg);
    for (unsigned i = job.first; i < job.end; ++i) {
        const double* v = job.in + kInput * i;
        double* x = job.out + kOutput * i;
        project<85, 83>(v, v + 167, x);
        project<83, 85>(v, x, x + 170);
    }
    return nullptr;
}
}  // namespace

extern "C" OFB_EXPORT int project244(const double* in, double* out,
                                     unsigned count, unsigned workers) {
    if (!in || !out || count < 1 || count > 128 || workers < 1 ||
        workers > count || workers > 4) return 1;
    if (workers == 1) {
        Job job{in, out, 0, count};
        work(&job);
        return 0;
    }
#if defined(OFB_THREADS)
    Job jobs[4];
    pthread_t threads[4];
    unsigned started = 0;
    for (; started < workers; ++started) {
        jobs[started] = {in, out, count * started / workers, count * (started + 1) / workers};
        if (pthread_create(&threads[started], nullptr, work, &jobs[started])) break;
    }
    int status = started == workers ? 0 : 2;
    for (unsigned i = 0; i < started; ++i) {
        if (pthread_join(threads[i], nullptr)) status = 3;
    }
    return status;
#else
    return 1;
#endif
}
