// workops.py: compare shipped and experimental ARM graphs, never a GPU backend.
// Bytewise output (including tails, skipped routes and scaling) before timing.
// For a streaming read, rotate through more than a cluster's cache and measure
// one input column. Printed bytes are payload, not a hardware traffic counter.
#define _GNU_SOURCE
#include "ggml-cpu.h"
#include "ggml-quants.h"
#include <arm_neon.h>
#include <dlfcn.h>
#include <math.h>
#include <omp.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "work-head.h"

static uint32_t seed = 0x2b710a10;
static uint32_t draw(void) {
    seed ^= seed << 13;
    seed ^= seed >> 17;
    seed ^= seed << 5;
    return seed;
}

static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + 1e-9*t.tv_nsec;
}

static void weights(void * data, enum ggml_type type, size_t bytes, bool streaming) {
    const size_t size = ggml_type_size(type);
    const size_t n = bytes / size;
    const size_t count = streaming && n > 32768 ? 32768 : n;
    uint8_t * p = data;
    for (size_t i = 0; i < count; ++i, p += size) {
        for (size_t j = 0; j < size; ++j) {
            p[j] = i == 0 ? 0 : i == 1 ? 0xff : (uint8_t)draw();
        }
        uint16_t d[] = {0x1000 + draw()%8192, 0x1000 + draw()%8192};
        if (type == GGML_TYPE_F32) {
            float value = ((int)(draw()%65535)-32767)*1e-5f;
            memcpy(p,&value,sizeof(value));
            continue;
        }
        if (type == GGML_TYPE_BF16) {
            // Mix signs and magnitudes so reassociating a row can change its result.
            uint16_t bits = (draw() & 0x807f) | ((90 + draw()%47) << 7);
            memcpy(p, &bits, sizeof(bits));
        } else if (type == GGML_TYPE_Q6_K) {
            ((block_q6_K *)p)->d = d[0];
        } else {
            memcpy(p, d, type == GGML_TYPE_Q8_0 ? 2 : 4);
        }
    }
    for (size_t i = count; i < n; i += count) {
        memcpy((uint8_t *)data + i*size, data, (n-i < count ? n-i : count)*size);
    }
}

static void compare(FILE * ref, bool record, const float * result, size_t count) {
    for (size_t i = 0; i < count; ++i) {
        if (!isfinite(result[i])) abort();
    }
    if (record) {
        if (fwrite(result,sizeof(float),count,ref) != count) abort();
        return;
    }
    float * expected = malloc(count*sizeof(float));
    if (!expected || fread(expected,sizeof(float),count,ref) != count) abort();
    if (memcmp(result,expected,count*sizeof(float))) {
        for (size_t i = 0; i < count; ++i) {
            if (memcmp(&result[i],&expected[i],sizeof(float))) {
                fprintf(stderr,"index %zu: %a expected %a\n",i,result[i],expected[i]);
                exit(1);
            }
        }
    }
    free(expected);
}

enum { ROUTE_STEPS = 96, ROUTE_IDS = 4*8 };

static size_t matrix_case(FILE * ref, bool record, enum ggml_type type, int k, int m, int top,
                          int batch, bool down, int threads, bool pad, bool scale, const int32_t * replay) {
    const size_t matrix = ggml_row_size(type,k) * m;
    const int experts = top ? (ref ? 12 : 256) : 1;
    const size_t stride = matrix*experts;
    const size_t copies = ref || top ? 1 : 1 + (128u<<20)/stride;
    struct ggml_context * ctx = ggml_init((struct ggml_init_params){.mem_size=stride*copies+(12u<<20)});
    struct ggml_tensor * a = ggml_new_tensor_3d(ctx,type,k,m,experts*copies);
    weights(a->data,type,stride*copies,!ref);
    uint8_t * base = a->data;
    a = ggml_view_3d(ctx,a,k,m,experts,a->nb[1],a->nb[2],0);
    const int columns = top ? (down ? top : 1) : batch;
    struct ggml_tensor * b = ggml_new_tensor_3d(ctx,GGML_TYPE_F32,k+(pad?12:0),columns,top?batch:1);
    float * input = b->data;
    for (int64_t i = 0; i < ggml_nelements(b); ++i) {
        input[i] = i%17 ? ((int)(draw()%131071)-65535)*3e-5f : 0;
    }
    if (pad) b = ggml_view_3d(ctx,b,k,columns,top?batch:1,b->nb[1],b->nb[2],0);
    struct ggml_tensor * ids = NULL;
    struct ggml_tensor * dst;
    if (top) {
        ids = ggml_new_tensor_2d(ctx,GGML_TYPE_I32,top,batch);
        int32_t * route = ids->data;
        for (int j = 0; j < top*batch; ++j) {
            route[j] = (j*7+5)%experts;
        }
        if (ref && batch==4 && top==8) {
            // Experts hit four, three, two and one times. Repeated slots
            // and omissions on padded input exercise scatter and scaling.
            const int32_t pattern[ROUTE_IDS]={
                0,1,2,3,4,5,6,7,  8,0,1,2,4,5,6,9,  10,1,0,3,4,5,6,7,  11,9,3,4,0,5,6,7
            };
            memcpy(route,pattern,sizeof(pattern));
        }
        if (ref && pad && top>2) {
            route[1] = -1;
            route[2] = route[0];
        }
        struct ggml_tensor * factor = NULL;
        if (scale) {
            factor = ggml_new_tensor_1d(ctx,GGML_TYPE_F32,experts);
            for (int j = 0; j < experts; ++j) ((float *)factor->data)[j] = (j+1)*.375f;
        }
        dst = ggml_mul_mat_id_ext(ctx,a,b,ids,factor,NULL);
    } else {
        dst = ggml_mul_mat(ctx,a,b);
    }
    struct ggml_cgraph * graph = ggml_new_graph(ctx);
    ggml_build_forward_expand(graph,dst);
    struct ggml_cplan plan = ggml_graph_plan(graph,threads,NULL);
    plan.work_data = malloc(plan.work_size);
    if (!plan.work_data) abort();
    const size_t count = ggml_nelements(dst);
    const char * name = ggml_type_name(type);
    if (ref && record && !top && batch>1 && threads==6) {
        // Each verification column must reproduce a standalone release
        // decode, including its quantization and dot-product rounding.
        for (int c=0; c<batch; ++c) {
            struct ggml_tensor * col = ggml_view_1d(ctx,b,k,c*b->nb[1]);
            struct ggml_tensor * out = ggml_mul_mat(ctx,a,col);
            struct ggml_cgraph * serial = ggml_new_graph(ctx);
            ggml_build_forward_expand(serial,out);
            if (ggml_graph_compute_with_ctx(ctx,serial,threads)!=GGML_STATUS_SUCCESS) abort();
            compare(ref,true,out->data,m);
        }
    } else if (ref) {
        if (ggml_graph_compute(graph,&plan)!=GGML_STATUS_SUCCESS) abort();
        compare(ref,record,dst->data,count);
    } else {
        const int steps = replay ? ROUTE_STEPS : top ? 32 : (int)copies;
        const size_t bytes = matrix * (top ? top*batch : 1);
        double t0 = 0;
        for (int j = -1; j < steps; ++j) {
            if (j == 0) t0 = now();
            if (replay) {
                memcpy(ids->data,replay+(j<0?steps-1:j)*ROUTE_IDS,ROUTE_IDS*sizeof(*replay));
            } else if (ids) {
                for (int i = 0; i < top; ++i) ((int32_t *)ids->data)[i] = (i*31+j*top+256)%256;
            } else {
                a->data = base + (j<0 ? copies-1 : (size_t)j)*stride;
            }
            if (ggml_graph_compute(graph,&plan)!=GGML_STATUS_SUCCESS) abort();
        }
        double seconds = (now()-t0)/steps;
        printf("%s %d %d %d %zu %.4f %.3f\n",name,k,m,top,bytes,seconds*1e6,bytes/seconds/1e9);
    }
    free(plan.work_data);
    ggml_free(ctx);
    return count;
}

static size_t exercise(FILE * ref, bool record, enum ggml_type type, int k, int m, int top,
                       int batch, bool down, int threads, bool pad, bool scale) {
    return matrix_case(ref,record,type,k,m,top,batch,down,threads,pad,scale,NULL);
}

static void routed(const char *path) {
    FILE *file=fopen(path,"rb");
    if (!file) abort();
    const enum ggml_type type[]={GGML_TYPE_Q4_K,GGML_TYPE_Q5_K,GGML_TYPE_Q5_K,GGML_TYPE_Q6_K};
    int32_t ids[ROUTE_STEPS*ROUTE_IDS];
    for (int i=0; i<4; ++i) {
        if (fread(ids,sizeof(ids),1,file)!=1) abort();
        for (int j=0; j<ROUTE_STEPS*ROUTE_IDS; ++j) if (ids[j]<0 || ids[j]>=256) abort();
        matrix_case(NULL,false,type[i],i>=2?512:2048,i>=2?2048:512,8,4,i>=2,6,false,false,ids);
    }
    if (fgetc(file)!=EOF || ferror(file) || fclose(file)) abort();
}

// Interleave many narrow operations with real cross-thread dependencies:
// normalise several rows, then transpose into the next set of rows. Reuse
// the same pool and graph over multiple executions to exercise epoch reset.
static size_t rendezvous(FILE * ref, bool record, int threads) {
    const int side = 48, steps = 96, runs = ref ? 4 : 20;
    struct ggml_context * ctx = ggml_init((struct ggml_init_params){.mem_size=12u<<20});
    struct ggml_tensor * x = ggml_new_tensor_2d(ctx,GGML_TYPE_F32,side,side);
    float * values = x->data;
    for (int i = 0; i < side*side; ++i) values[i] = ((int)(draw()%131071)-65535)*3e-5f;
    struct ggml_tensor * y = x;
    for (int i = 0; i < steps; ++i) {
        y = ggml_cont(ctx, ggml_transpose(ctx, ggml_rms_norm(ctx, y, 1e-5f)));
    }
    struct ggml_cgraph * graph = ggml_new_graph(ctx);
    ggml_build_forward_expand(graph,y);
    struct ggml_threadpool_params params = ggml_threadpool_params_default(threads);
    struct ggml_threadpool * pool = ggml_threadpool_new(&params);
    struct ggml_cplan plan = ggml_graph_plan(graph,threads,pool);
    if (!pool || plan.n_threads!=threads) abort();
    plan.work_data = plan.work_size ? malloc(plan.work_size) : NULL;
    if (plan.work_size && !plan.work_data) abort();
    double start = 0;
    for (int i = -1; i < runs; ++i) {
        if (i == 0) start = now();
        values[i+1] = (i+1)*.25f;
        if (ggml_graph_compute(graph,&plan)!=GGML_STATUS_SUCCESS) abort();
        if (ref && i>=0) compare(ref,record,y->data,side*side);
    }
    if (!ref) printf("sync 0 0 0 0 %.4f 0\n", (now()-start)*1e6/runs);
    free(plan.work_data);
    ggml_threadpool_free(pool);
    ggml_free(ctx);
    return runs * side * side;
}

// Record individually padded, one-token reference graphs. Replay the
// identical F16 masks and inputs as one verification, crossing 256/512
// and pruning full groups as well as the unused cache tail.
static size_t attention(FILE * ref, bool record, int past, int width, int d, int window) {
    const int heads=d==256?16:32, kv=heads/8, cells=(past+width+255)/256*256;
    struct ggml_context * ctx=ggml_init((struct ggml_init_params){.mem_size=(16u<<20)+cells*kv*d*4u});
    struct ggml_tensor * q=ggml_new_tensor_3d(ctx,GGML_TYPE_F32,d,width,heads);
    struct ggml_tensor * k=ggml_new_tensor_3d(ctx,GGML_TYPE_F16,d,cells,kv);
    struct ggml_tensor * v=ggml_new_tensor_3d(ctx,GGML_TYPE_F16,d,cells,kv);
    struct ggml_tensor * m=ggml_new_tensor_2d(ctx,GGML_TYPE_F16,cells,width);
    struct ggml_tensor * sinks=d==128?ggml_new_tensor_1d(ctx,GGML_TYPE_F32,heads):NULL;
    if (sinks) {
        for (int h=0; h<heads; ++h) ((float *)sinks->data)[h]=h%2?-2.0f:6.0f;
    }
    for (int i=0; i<d*width*heads; ++i) ((float *)q->data)[i]=((int)(draw()%65535)-32767)*3e-5f;
    for (int i=0; i<d*cells*kv; ++i) {
        ((ggml_fp16_t *)k->data)[i]=ggml_fp32_to_fp16(((int)(draw()%65535)-32767)*3e-5f);
        ((ggml_fp16_t *)v->data)[i]=ggml_fp32_to_fp16(((int)(draw()%65535)-32767)*3e-5f);
    }
    for (int i=0; i<width; ++i) {
        for (int j=0; j<cells; ++j) {
            const bool keep=j<=past+i && (!window || j>past+i-window) &&
                (d==128 || past<2048 || j>past-32 || (j/4)%2==0);
            ((ggml_fp16_t *)m->data)[i*cells+j]=ggml_fp32_to_fp16(keep?0:-INFINITY);
        }
    }
    for (int i=0; i<(record?width:1); ++i) {
        const int end=(past+i+256)/256*256;
        struct ggml_tensor * out=ggml_flash_attn_ext(ctx,
            record?ggml_view_3d(ctx,q,d,1,heads,q->nb[1],q->nb[2],i*q->nb[1]):q,
            record?ggml_view_3d(ctx,k,d,end,kv,k->nb[1],k->nb[2],0):k,
            record?ggml_view_3d(ctx,v,d,end,kv,v->nb[1],v->nb[2],0):v,
            record?ggml_view_2d(ctx,m,end,1,end*sizeof(ggml_fp16_t),i*m->nb[1]):m,
            1.0f/sqrtf(d),0,0);
        if (sinks) ggml_flash_attn_ext_set_sinks(out,sinks);
        struct ggml_cgraph * graph=ggml_new_graph(ctx);
        ggml_build_forward_expand(graph,out);
        if (ref) {
            if (ggml_graph_compute_with_ctx(ctx,graph,6)!=GGML_STATUS_SUCCESS) abort();
            compare(ref,record,out->data,ggml_nelements(out));
        } else {
            const int runs=cells>8192?4:16;
            struct ggml_cplan plan=ggml_graph_plan(graph,6,NULL);
            plan.work_data=malloc(plan.work_size);
            if (!plan.work_data || plan.n_threads!=6) abort();
            double start=0;
            for (int it=-1; it<runs; ++it) {
                if (it==0) start=now();
                if (ggml_graph_compute(graph,&plan)!=GGML_STATUS_SUCCESS) abort();
            }
            const double us=(now()-start)*1e6/runs;
            printf("gqa %d %d %d 0 %.4f 0\n",d,past+width,window,us);
            free(plan.work_data);
        }
    }
    ggml_free(ctx);
    return d*heads*width;
}

static uint64_t scan(const uint8_t * p, size_t bytes) {
    uint64_t sum = 0;
    #pragma omp parallel for num_threads(6) schedule(static) reduction(^:sum)
    for (size_t j = 0; j < bytes; j+=4096) {
        uint8x16_t x[4] = {0};
        for (int i = 0; i < 4096; i+=64) {
            for (int lane = 0; lane < 4; ++lane) x[lane]=veorq_u8(x[lane],vld1q_u8(p+j+i+lane*16));
        }
        sum ^= vaddvq_u64(vreinterpretq_u64_u8(veorq_u8(veorq_u8(x[0],x[1]),veorq_u8(x[2],x[3]))));
    }
    return sum;
}

static void bandwidth(void) {
    const size_t bytes = 256u<<20;
    uint8_t * p = malloc(bytes);
    if (!p) abort();
    for (size_t i = 0; i < bytes; i+=4096) memset(p+i,(uint8_t)draw(),4096);
    p[17] = p[16]^1;
    if (!scan(p,bytes)) abort();
    double start = now();
    uint64_t result = scan(p,bytes);
    double elapsed = now()-start;
    if (!result) abort();
    printf("read 0 0 0 %zu %.4f %.3f\n",bytes,elapsed*1e6,bytes/elapsed/1e9);
    free(p);
}

// Exact logits for every retained row and negative infinity everywhere
// else, including repeated execution when the previous mask is dirty.
static void draft_head(FILE *ref, bool record) {
    const int k=2048, m=248320;
    struct ggml_context *ctx=ggml_init((struct ggml_init_params){.mem_size=ggml_row_size(GGML_TYPE_Q6_K,k)*m+(16u<<20)});
    struct ggml_tensor *w=ggml_new_tensor_2d(ctx,GGML_TYPE_Q6_K,k,m);
    weights(w->data,w->type,ggml_nbytes(w),false);
    struct ggml_tensor *x=ggml_new_tensor_1d(ctx,GGML_TYPE_F32,k);
    struct ggml_tensor *out=record?ggml_mul_mat(ctx,w,x):a3i_draft_scores(ctx,w,x);
    GGML_ASSERT(out->ne[0]==m && ggml_nrows(out)==1);
    struct ggml_cgraph *graph=ggml_new_graph(ctx);
    ggml_build_forward_expand(graph,out);
    float *expected=malloc(m*sizeof(float));
    if (!expected) abort();
    for (int n=0; n<2; ++n) {
        for (int j=0; j<k; ++j) ((float *)x->data)[j]=((int)(draw()%131071)-65535)*3e-5f;
        float *scores=out->data;
        for (int i=0; i<m; ++i) scores[i]=INFINITY;
        if (ggml_graph_compute_with_ctx(ctx,graph,6)!=GGML_STATUS_SUCCESS) abort();
        if (record) {
            compare(ref,true,scores,m);
        } else {
            if (fread(expected,sizeof(float),m,ref)!=(size_t)m) abort();
            for (int i=0; i<m; ++i) {
                const bool kept=i<A3I_DRAFT_PREFIX || i>=m-A3I_DRAFT_TAIL;
                if (kept ? memcmp(scores+i,expected+i,sizeof(float))!=0 : scores[i]!=-INFINITY) {
                    fprintf(stderr,"wrong proposal score at row %d: %a\n",i,scores[i]);
                    exit(1);
                }
            }
        }
    }
    free(expected);
    ggml_free(ctx);
    if ((!record && (fgetc(ref)!=EOF || ferror(ref))) || fclose(ref)) abort();
    printf("%s %d\n",record?"recorded":"matched",2*m);
}

int main(int argc, char ** argv) {
    if (argc!=2 && argc!=3) return 2;
    ggml_cpu_init();
    Dl_info info;
    if (!dladdr(dlsym(RTLD_NEXT,"ggml_graph_compute"),&info)) return 2;
    printf("CPU %s\n",info.dli_fname);
    const bool gqa=!strcmp(argv[1],"gqa"), quad=!strcmp(argv[1],"quad");
    const bool route=argc==3 && !strcmp(argv[1],"routed");
    if (route || gqa || quad || !strcmp(argv[1],"stream")) {
        int cpu[6] = {-1,-1,-1,-1,-1,-1};
        #pragma omp parallel num_threads(6)
        {
            cpu[omp_get_thread_num()] = sched_getcpu();
        }
        printf("placement %d %d %d %d %d %d\n",cpu[0],cpu[1],cpu[2],cpu[3],cpu[4],cpu[5]);
        if (route) {
            routed(argv[2]);
            return 0;
        }
        if (quad) {
            const int dims[][2]={{2048,12288},{4096,2048},{2048,8192},{8192,260},
                                 {256,8192},{2048,512},{512,2048},{2048,64}};
            for (size_t i=0; i<sizeof(dims)/sizeof(dims[0]); ++i) {
                exercise(NULL,false,GGML_TYPE_Q8_0,dims[i][0],dims[i][1],0,4,false,6,false,false);
            }
            return 0;
        }
        if (gqa) {
            attention(NULL,false,512,1,256,0);
            attention(NULL,false,3568,1,256,0);
            attention(NULL,false,4863,1,128,513);
            attention(NULL,false,8191,1,128,0);
            attention(NULL,false,17407,1,128,0);
            return 0;
        }
        bandwidth();
        rendezvous(NULL,false,6);
        exercise(NULL,false,GGML_TYPE_Q8_0,2048,12288,0,1,false,6,false,false);
        exercise(NULL,false,GGML_TYPE_Q8_0,4096,2048,0,1,false,6,false,false);
        exercise(NULL,false,GGML_TYPE_Q8_0,8192,260,0,1,false,6,false,false);
        exercise(NULL,false,GGML_TYPE_Q8_0,256,8192,0,1,false,6,false,false);
        exercise(NULL,false,GGML_TYPE_BF16,2048,8192,0,1,false,6,false,false);
        exercise(NULL,false,GGML_TYPE_BF16,2048,512,0,1,false,6,false,false);
        exercise(NULL,false,GGML_TYPE_Q6_K,2048,248320,0,1,false,6,false,false);
        exercise(NULL,false,GGML_TYPE_Q4_K,2048,512,8,1,false,6,false,false);
        exercise(NULL,false,GGML_TYPE_Q5_K,2048,512,8,1,false,6,false,false);
        exercise(NULL,false,GGML_TYPE_Q5_K,512,2048,8,1,true,6,false,false);
        exercise(NULL,false,GGML_TYPE_Q6_K,512,2048,8,1,true,6,false,false);
        return 0;
    }
    if (argc==3 && (!strcmp(argv[1],"full-head") || !strcmp(argv[1],"short-head"))) {
        const bool full=!strcmp(argv[1],"full-head");
        FILE *ref=fopen(argv[2],full?"wbx":"rb");
        if (!ref) return 2;
        draft_head(ref,full);
        return 0;
    }
    const bool deep = !strcmp(argv[1],"serial-attention") || !strcmp(argv[1],"verify-attention");
    const bool serial = deep || !strcmp(argv[1],"single") || !strcmp(argv[1],"columns");
    bool record = !strcmp(argv[1],"record") || !strcmp(argv[1],"single") || !strcmp(argv[1],"serial-attention");
    if (argc!=3 || (!serial && !record && strcmp(argv[1],"check"))) return 2;
    FILE * file = fopen(argv[2],record?"wbx":"rb");
    if (!file) return 2;
    const enum ggml_type types[] = {GGML_TYPE_Q8_0,GGML_TYPE_Q4_K,GGML_TYPE_Q5_K,GGML_TYPE_Q6_K};
    size_t total = 0;
    for (int i = 0; i < 4; ++i) {
        const int widths[] = {256,512,768,2048,4096,8192};
        for (int j = 0; j < 6; ++j) {
            for (int m = 63; m <= 65; ++m) {
                for (int k = 0; k < 2; ++k) {
                    total += exercise(file,record,types[i],widths[j],m,0,1,false,k?6:1,k,false);
                    total += exercise(file,record,types[i],widths[j],m,8,1,k,6,m!=64,j==1);
                }
            }
        }
        total += exercise(file,record,types[i],2048,512,8,1,false,6,false,false);
        total += exercise(file,record,types[i],512,2048,8,1,true,6,false,false);
        total += exercise(file,record,types[i],2048,2048,0,1,false,6,false,false);
        total += exercise(file,record,types[i],768,47,3,1,true,4,true,false);
        total += exercise(file,record,types[i],512,99,4,3,false,4,true,true);
        total += exercise(file,record,types[i],768,128,0,4,false,4,false,false);
    }
    for (int j = 1; j <= 9; ++j) {
        total += exercise(file,record,GGML_TYPE_Q8_0,32*j,259,0,1,false,6,false,false);
    }
    const int bf16[] = {3,4,13,16,255,256,1024,2048};
    for (size_t i = 0; i < sizeof(bf16)/sizeof(bf16[0]); ++i) {
        for (int m = 7; m <= 17; ++m) {
            total += exercise(file,record,GGML_TYPE_BF16,bf16[i],m,0,1,false,1,true,false);
        }
        total += exercise(file,record,GGML_TYPE_BF16,bf16[i],519,0,1,false,6,false,false);
    }
    total += exercise(file,record,GGML_TYPE_BF16,2048,8192,0,1,false,6,false,false);
    total += rendezvous(file,record,4);
    total += rendezvous(file,record,6);
    if (serial) {
        const enum ggml_type dense[] = {GGML_TYPE_Q8_0,GGML_TYPE_BF16,GGML_TYPE_F32,GGML_TYPE_Q6_K};
        for (int n=2; n<=4; ++n) {
            for (int i=0; i<4; ++i) {
                for (int m=63; m<=65; ++m) {
                    total += exercise(file,record,dense[i],2048,m,0,n,false,6,m!=64,false);
                }
            }
            total += exercise(file,record,GGML_TYPE_Q8_0,96,34,0,n,false,6,false,false);
            total += exercise(file,record,GGML_TYPE_Q8_0,8192,260,0,n,false,6,false,false);
            total += exercise(file,record,GGML_TYPE_Q8_0,256,8192,0,n,false,6,true,false);
            total += exercise(file,record,GGML_TYPE_Q8_0,2048,12288,0,n,false,6,false,false);
            total += exercise(file,record,GGML_TYPE_BF16,2048,8192,0,n,false,6,false,false);
        }
    }
    if (deep) {
        for (int i=1; i<4; ++i) {
            total+=exercise(file,record,types[i],2048,515,8,4,false,6,true,true);
            total+=exercise(file,record,types[i],512,2048,8,4,true,6,false,false);
            total+=exercise(file,record,types[i],768,91,8,4,true,6,true,true);
        }
        const int depths[] = {221,254,255,256,510,511,512,2047,3500};
        for (size_t i=0; i<sizeof(depths)/sizeof(depths[0]); ++i) {
            for (int n=2; n<=4; ++n) total += attention(file,record,depths[i],n,256,0);
        }
        total += attention(file,record,512,1,256,0);
        total += attention(file,record,3568,1,256,0);
        total += attention(file,record,4863,1,128,513);
        total += attention(file,record,8191,1,128,0);
        total += attention(file,record,17407,1,128,0);
    }
    if ((!record && (fgetc(file)!=EOF || ferror(file))) || fclose(file)) abort();
    printf("%s %zu\n",record?"recorded":"matched",total);
    return 0;
}
