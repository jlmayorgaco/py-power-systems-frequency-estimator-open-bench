#include <pthread.h>
#include <wasm_simd128.h>
struct Job { const double *y,*truth; double *out; unsigned start,stop,samples; };
static void *work(void *opaque) {
    Job &j=*static_cast<Job *>(opaque);
    for(unsigned s=j.start;s<j.stop;++s) {
        unsigned base=s*j.samples, i=0;
        for(;i+1<j.samples;i+=2) {
            v128_t a=wasm_v128_load(j.y+base+i), b=wasm_v128_load(j.truth+base+i);
            v128_t d=wasm_f64x2_sub(a,b);
            wasm_v128_store(j.out+base+i,wasm_f64x2_mul(d,d));
        }
        for(;i<j.samples;++i) {
            double d=j.y[base+i]-j.truth[base+i]; j.out[base+i]=d*d;
        }
    }
    return nullptr;
}
extern "C" int terms_batch(const double *y,const double *truth,double *out,
                           unsigned streams,unsigned samples,unsigned workers) {
    if(!y||!truth||!out||!streams||streams>128||!samples||samples>65536||!workers||workers>4) return 1;
    if(workers>streams) workers=streams;
    Job jobs[4]; pthread_t threads[4]; unsigned started=0;
    for(unsigned k=0;k<workers;++k) {
        jobs[k]={y,truth,out,streams*k/workers,streams*(k+1)/workers,samples};
        if(workers==1) { work(&jobs[k]); return 0; }
        if(pthread_create(&threads[k],nullptr,work,&jobs[k])) {
            for(unsigned j=0;j<started;++j) pthread_join(threads[j],nullptr);
            return 2;
        }
        ++started;
    }
    for(unsigned k=0;k<started;++k) if(pthread_join(threads[k],nullptr)) return 3;
    return 0;
}
