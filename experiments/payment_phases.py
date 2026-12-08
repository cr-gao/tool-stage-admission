"""Trusted, phase-instrumented payment operations shared by diagnostics and sessions."""
import contextlib
import time


class Phases:
    def __init__(self, enabled=True):
        self.enabled=enabled;self.rows=[]

    @contextlib.contextmanager
    def mark(self,name):
        if not self.enabled:
            yield;return
        import resource
        before=resource.getrusage(resource.RUSAGE_SELF)
        start=time.monotonic();cpu=time.process_time();thread=time.thread_time()
        try:yield
        finally:
            after=resource.getrusage(resource.RUSAGE_SELF)
            self.rows.append(dict(name=name,start_mono_s=start,end_mono_s=time.monotonic(),
                cpu_s=time.process_time()-cpu,thread_cpu_s=time.thread_time()-thread,
                minor_faults=after.ru_minflt-before.ru_minflt,major_faults=after.ru_majflt-before.ru_majflt,
                voluntary_switches=after.ru_nvcsw-before.ru_nvcsw,
                involuntary_switches=after.ru_nivcsw-before.ru_nivcsw,
                maxrss_kib=after.ru_maxrss,
                schedstat_wait_s=None,schedstat_note='Unavailable: host sched_schedstats disabled; no zero-wait inference.'))


def execute(path,index,phases,preloaded=None):
    import numpy as np
    import pandas as pd
    if preloaded is None:
        with phases.mark('read_parse'):source=pd.read_csv(path)
    else:source=preloaded
    with phases.mark('dataframe_copy'):frame=source.copy(deep=True)
    del source
    if index==1:
        with phases.mark('sort'):ordered=frame.sort_values(['merchant','eur_amount'])
        with phases.mark('groupby'):groups=ordered.groupby('merchant').size()
        with phases.mark('validate'):
            result=dict(rows=len(frame),groups=len(groups),
                sum_cents=int(np.rint(frame.eur_amount.to_numpy()*100).sum()),
                sorted=bool(pd.MultiIndex.from_frame(ordered[['merchant','eur_amount']]).is_monotonic_increasing))
    else:
        with phases.mark('aggregate'):
            agg=frame.groupby('merchant').agg(n=('eur_amount','size'),mean_amount=('eur_amount','mean'),sum_amount=('eur_amount','sum')).reset_index()
        with phases.mark('join'):joined=frame.merge(agg,on='merchant',validate='many_to_one')
        with phases.mark('validate'):
            result=dict(joined_rows=len(joined),count_checksum=int(joined['n'].sum()),
                sum_cents=int(round(agg.sum_amount.sum()*100)),weighted_mean_cents=int(round((agg.mean_amount*agg.n).sum()*100)))
    return result


def expected(source,scale):
    import numpy as np
    counts=source.groupby('merchant').size()
    cents=int(np.rint(source.eur_amount.to_numpy()*100).sum())*scale
    return [dict(rows=len(source)*scale,groups=len(counts),sum_cents=cents,sorted=True),
            dict(joined_rows=len(source)*scale,count_checksum=sum(int(v)**2 for v in counts)*scale**2,
                 sum_cents=cents,weighted_mean_cents=cents)]
