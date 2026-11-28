"""Exact DMD with training-only scalar detrending and held-out validation.

Eigenfrequency convention follows CGYRO: f(t) = mode*exp((gamma-i*omega)*t).
This fits saved observables, not the full gyrokinetic evolution operator.
"""
import os
os.environ['OPENBLAS_NUM_THREADS']='1'
os.environ['OMP_NUM_THREADS']='1'
import numpy as np
from scipy.linalg import svd


def prepare(t, values, weights, train_fraction=.7):
    t=np.asarray(t,dtype=float)
    values=np.asarray(values,dtype=np.complex128)
    weights=np.asarray(weights,dtype=float)
    if len(t)<10 or values.shape!=(len(t),len(weights)):
        raise ValueError('inconsistent or insufficient snapshots')
    if not (np.isfinite(values).all() and np.isfinite(t).all() and np.all(weights>0)):
        raise ValueError('invalid snapshots or weights')
    dt=float(np.median(np.diff(t)))
    if dt<=0 or not np.allclose(np.diff(t),dt,atol=1e-9,rtol=1e-9):
        raise ValueError('DMD requires strictly increasing uniform sample times')
    ntrain=len(t) if train_fraction==1 else int(np.floor(train_fraction*len(t)))
    if not 3<=ntrain<=len(t): raise ValueError('invalid training size')
    weighted=values.T*np.sqrt(weights[:,None])
    norm=np.linalg.norm(weighted,axis=0)
    if np.any(norm==0): raise ValueError('zero field norm')
    tau=t-t[0]
    trend=float(np.polyfit(tau[:ntrain],np.log(norm[:ntrain]),1)[0])
    scaled=weighted*np.exp(-trend*tau)[None,:]
    scale=float(np.linalg.norm(scaled[:,:ntrain]))
    scaled/=scale
    u,s,vh=svd(scaled[:,:ntrain-1],full_matrices=False,check_finite=False)
    return dict(t=t,tau=tau,dt=dt,values=values,weights=weights,ntrain=ntrain,
        trend=trend,scale=scale,x=scaled,u=u,s=s,vh=vh)


def fit(p, rank):
    x=p['x']; n=p['ntrain']; s=p['s']
    r=min(int(rank),int(np.count_nonzero(s>s[0]*1e-12)))
    u=p['u'][:,:r];v=p['vh'][:r].conj().T
    yv=(x[:,1:n]@v)/s[:r]
    lam,z=np.linalg.eig(u.conj().T@yv)
    if np.any(abs(lam)==0): raise ValueError('zero DMD eigenvalue')
    exp=np.log(lam)/p['dt']
    modes=yv@z
    modes/=np.linalg.norm(modes,axis=0)[None,:]
    if np.max(exp.real[:,None]*p['tau'][None,:])>500:
        raise ValueError('unbounded forecast from spurious DMD root')
    temporal=np.exp(exp[:,None]*p['tau'][None,:])
    # Least-squares amplitudes over ALL training snapshots, equation (11) in
    # Dudkovskaia et al. (2025). Held-out data never enter this fit.
    vtrain=temporal[:,:n]
    gram=(modes.conj().T@modes)*(vtrain.conj()@vtrain.T)
    rhs=np.sum(vtrain.conj()*(modes.conj().T@x[:,:n]),axis=1)
    b=np.linalg.lstsq(gram,rhs,rcond=1e-12)[0]
    coeff=b[:,None]*temporal
    pred=modes@coeff
    err=np.linalg.norm(pred-x,axis=0)/np.linalg.norm(x,axis=0)
    gamma=exp.real+p['trend']; omega=-exp.imag
    amp=abs(coeff)
    order=np.argsort(amp[:,-1])[::-1]
    restore=p['scale']*np.exp(p['trend']*p['tau'])
    physical=pred*restore[None,:]/np.sqrt(p['weights'])[:,None]
    derivative=(modes@((exp+p['trend'])[:,None]*coeff))*restore[None,:]/np.sqrt(p['weights'])[:,None]
    physical_weighted_error=(pred-x)*restore[None,:]
    physical_weighted=x*restore[None,:]
    def metric(sel):
        return dict(relative_l2_detrended=float(np.linalg.norm((pred-x)[:,sel])/np.linalg.norm(x[:,sel])),
            relative_l2_physical=float(np.linalg.norm(physical_weighted_error[:,sel])/np.linalg.norm(physical_weighted[:,sel])),
            point_relative_rms=float(np.sqrt(np.mean(err[sel]**2))),
            point_relative_max=float(np.max(err[sel])))
    rec=dict(rank_requested=int(rank),rank_used=r,t_start=float(p['t'][0]),t_end=float(p['t'][-1]),
        samples=len(p['t']),sample_spacing=p['dt'],train_end=float(p['t'][n-1]),training_samples=n,
        scalar_trend=p['trend'],singular_ratios=(s[:min(20,len(s))]/s[0]).tolist(),
        amplitude_fit_condition=float(np.linalg.cond(gram)),training_error=metric(slice(0,n)),
        holdout_error=None if n==len(p['t']) else metric(slice(n,None)),
        all_error=metric(slice(None)),poles=[dict(index=int(j),gamma=float(gamma[j]),omega=float(omega[j]),
            amplitude_initial=float(amp[j,0]*restore[0]),amplitude_final=float(amp[j,-1]*restore[-1]),
            ratio_to_largest_final=float(amp[j,-1]/np.max(amp[:,-1])),
            singular_value_at_requested_rank=float(s[r-1]/s[0])) for j in order])
    extra=dict(t=p['t'],prediction=physical.T,derivative=derivative.T,point_error=err,
        profiles=(modes[:,order]/np.sqrt(p['weights'])[:,None]).T,
        gamma=gamma[order],omega=omega[order],
        amplitude=amp[order]*restore[None,:],
        coefficients=coeff[order]*restore[None,:],sqrt_weights=np.sqrt(p['weights']))
    return rec,extra


def proxy_frequency(field,derivative):
    """Continuous saved-field reconstruction; not exact internal-step replay."""
    field=np.asarray(field).T;derivative=np.asarray(derivative).T
    amp=abs(field);local=np.zeros_like(field)
    valid=amp>1e-12
    np.divide(1j*derivative,field,out=local,where=valid)
    den=np.sum(amp,axis=0)
    mean=np.sum(amp*local,axis=0)/den
    spread=np.sum(amp*(abs((local-mean).real)+1j*abs((local-mean).imag)),axis=0)/den/abs(mean)
    return mean,abs(spread)


def overlap(a,b,w):
    return float(abs(np.vdot(a*w,b))/np.sqrt(np.vdot(a*w,a).real*np.vdot(b*w,b).real))


def select_pole(rec,omega, radius=.06):
    # Follow the largest reconstructed component in a declared frequency band.
    # Nearest frequency alone can select a tiny spurious root while missing the
    # main member of an unresolved negative-frequency family.
    candidates=[p for p in rec['poles'] if abs(p['omega']-omega)<radius]
    return max(candidates,key=lambda p:p['amplitude_final']) if candidates else None
