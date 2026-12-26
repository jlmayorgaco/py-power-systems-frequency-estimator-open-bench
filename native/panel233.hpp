#ifndef OFB_PANEL233_HPP
#define OFB_PANEL233_HPP

// Frozen P03 IPDFT/TFT batch evaluator. See the config layout below.
#if defined(_WIN32)
#  if defined(OFB_PANEL233_BUILD)
#    define OFB_PANEL233_API __declspec(dllexport)
#  else
#    define OFB_PANEL233_API __declspec(dllimport)
#  endif
#elif defined(__GNUC__) || defined(__clang__)
#  define OFB_PANEL233_API __attribute__((visibility("default")))
#else
#  define OFB_PANEL233_API
#endif

extern "C" {
OFB_PANEL233_API int ofb_panel233_version(void);

// method 1: IPDFT; method 2: TFT. Returns 0 on success, -1 for invalid
// pointers/lengths/method, and -2 for a config that is not the frozen P03
// shape, and -3 for a non-finite input or coefficient. out_n must equal n.
// Non-overlapping buffers only. 0 <= n <= 8001, including empty batches. Validation finishes before any output is written.
// The function resets estimator state per call, matching estimate(t, v).
//
// IPDFT config (config_n=4+6*333): [sz=333, k_nom=2, res=10000/333,
// nominal_f=60, basis_real[3][333] row-major, basis_imag[3][333] row-major].
// TFT config (config_n=2+4*333): [N=333, w_nom=2*pi*60,
// h0_real[333], h0_imag[333], h1_real[333], h1_imag[333]].
OFB_PANEL233_API int ofb_panel233_run(int method, const double* v, int n,
                                     const double* config, int config_n,
                                     double* hz, int out_n);
}

#endif
