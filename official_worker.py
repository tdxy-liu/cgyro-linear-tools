"""Isolated GACODE bridge: preserve native plotting and expose failures explicitly."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import traceback

def main(spec):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np
    import fitz
    root=Path(spec['root']);source=Path(spec['source']);out=Path(spec['output']);options=spec['options']
    sys.path[:0]=[str(root/'f2py'),str(root/'f2py/pygacode')]
    from pygacode.cgyro.data_plot import cgyrodata_plot
    from pygacode.cgyro.data_dump import cgyrodata_dump
    from core import dump
    from official import PLOTS
    from plot_style import DEFAULTS, configure, finish
    from matplotlib.text import Text
    original_set_text=Text.set_text
    def set_text(self,text):
        # Current GACODE hbcut titles contain double-escaped xi/theta macros.
        if isinstance(text,str) and '$' in text:
            text=text.replace(r'\\xi',r'\xi').replace(r'\\theta',r'\theta')
        return original_set_text(self,text)
    Text.set_text=set_text
    logs=[];errors=[];pages=[];exports=[]
    provenance={'source':str(source),'gacode_root':str(root),'reader_sha256':hashlib.sha256((root/'f2py/pygacode/cgyro/data.py').read_bytes()).hexdigest(),
                'plotter_sha256':hashlib.sha256((root/'f2py/pygacode/cgyro/data_plot.py').read_bytes()).hexdigest(),'options':options,
                'adapters':['Selective loading','Infer binary H precision from complete history shape','Fix double-escaped xi/theta titles for MathText']}

    def data(kind):
        # Selective file reads avoid loading a large H history for a simple frequency plot.
        allowed={'.cgyro.freq'}
        if kind in ('ball','hball','hb','hbcut','read_data'):allowed.update(['.cgyro.phib','.cgyro.aparb','.cgyro.bparb'])
        if kind in ('hball','hb','hbcut'):allowed.add('.cgyro.hb')
        class SelectedData(cgyrodata_plot):
            def extract(self,name):
                if name in ('.cgyro.freq','.cgyro.phib','.cgyro.aparb','.cgyro.bparb','.cgyro.hb') and name not in allowed:return '', 'null', []
                file=source/('bin'+name)
                if file.is_file() and file.stat().st_size>int(options.get('memory_limit_mb',1024))*1024**2:raise ValueError(str(file.name)+' 超过单文件读取上限；在高级参数调整 memory_limit_mb')
                if name=='.cgyro.hb' and file.is_file():
                    n=2*self.n_radial*self.n_theta*self.n_species*self.n_xi*self.n_energy*self.n_time
                    size=file.stat().st_size
                    if size not in (4*n,8*n):raise ValueError('H 历史尺寸与官方网格 / 时间元数据不一致')
                    # CGYRO can emit H as float32 even when fields have HIPREC=1.
                    return '', 'bin', np.fromfile(file,dtype='<f4' if size==4*n else '<f8')
                return super().extract(name)
        d=SelectedData(str(source)+os.sep,silent=True,fast=True)
        d.getdata()
        return d

    def xin(d):
        x=d.plot_dictinit();unknown=set(options)-set(x)-{'memory_limit_mb','dt','nstd','observables','mmin','tol','eps','sample_step','time_fraction'}
        if unknown:raise ValueError('未知官方绘图参数：'+', '.join(sorted(unknown)))
        x.update({k:v for k,v in options.items() if k in x});x['fig']=None;x['ftype']='pdf'
        if not 0<=int(x['spec'])<d.n_species:raise ValueError('物种索引超出范围（从 0 开始）')
        if not 0<=int(x['field'])<d.n_field:raise ValueError('场索引超出范围（0=φ，1=A∥，2=B∥）')
        return x

    utility=spec.get('utility')
    if utility in ('read_data','flux_dump','ky_flux_dump'):
        d=data('read_data' if utility=='read_data' else 'freq');x=xin(d)
        if utility=='read_data':
            values={k:v for k,v in vars(d).items() if isinstance(v,np.ndarray) and v.dtype!=object}
            np.savez_compressed(out/'official_arrays.npz',**values)
            dump(out/'array_shapes.json',{k:dict(shape=list(v.shape),dtype=str(v.dtype)) for k,v in values.items()});exports=['official_arrays.npz','array_shapes.json']
        else:
            # Share the already loaded native metadata with the official dumper.
            obj=cgyrodata_dump.__new__(cgyrodata_dump);obj.__dict__.update(d.__dict__)
            getattr(obj,'dump_flux' if utility=='flux_dump' else 'dump_ky_flux')(x)
            exports=[p.name for p in out.glob('out.*')]
    elif utility:
        stage=out/'working_copy';stage.mkdir()
        needed={'input.cgyro','input.cgyro.gen','out.cgyro.time','out.cgyro.grids','out.cgyro.equilibrium','out.cgyro.freq','out.cgyro.version','input.gacode','input.gacode.geo'}
        if utility=='restart_info':needed.add('bin.cgyro.restart')
        if utility=='cgyrodmd':needed.update(['bin.cgyro.phib','bin.cgyro.aparb','bin.cgyro.bparb'])
        if utility=='converge':needed.update(['bin.cgyro.ky_flux','out.cgyro.ky_flux'])
        limit=int(options.get('memory_limit_mb',1024))*1024**2
        for name in needed:
            file=source/name
            if not file.is_file():continue
            if file.stat().st_size>limit:raise ValueError(name+' 超过工作副本大小上限')
            shutil.copy2(file,stage/name)
        scripts={'parse':'cgyro_parse.py','mpi':'cgyro_mpi_grid.py','restart_info':'restart_info.py','cgyro_json':'cgyro_json','cgyrodmd':'cgyrodmd','converge':'cgyro_converge'}
        script=root/'cgyro/bin'/scripts[utility];args=[]
        if utility=='restart_info':args=['-d',str(stage)]
        if utility=='cgyro_json':args=['-e',str(stage)]
        if utility=='converge':args=['-dir',str(stage),'-dt',str(options.get('dt',200)),'-nstd',str(options.get('nstd',3)),'-species',str(options.get('spec',0))]
        if utility=='cgyrodmd':args=['-e',str(stage),'-ext','pdf','-noplot','-obs',str(options.get('observables','phi,apar,bpar')),'-mmin',str(options.get('mmin',1)),'-tol',str(options.get('tol',.005)),'-eps',str(options.get('eps',.01)),'-k',str(options.get('sample_step',-1)),'-tmax',str(options.get('time_fraction',1))]
        env=dict(os.environ,GACODE_ROOT=str(root),PYTHONPATH=os.pathsep.join([str(root/'f2py'),str(root/'f2py/pygacode')]))
        if utility=='mpi' and not (stage/'input.cgyro.gen').exists():subprocess.run([sys.executable,str(root/'cgyro/bin/cgyro_parse.py')],cwd=stage,env=env,check=True)
        p=subprocess.run([sys.executable,str(script),*args],cwd=stage,env=env,capture_output=True,text=True,timeout=800)
        logs.append(p.stdout+p.stderr)
        if p.returncode:raise RuntimeError(logs[-1])
        if 'ERROR' in p.stdout:errors.append(p.stdout)
        exports=[str(f.relative_to(out)) for f in stage.iterdir() if f.is_file() and (f.name not in needed or (utility=='parse' and f.name=='input.cgyro.gen'))]
    else:
        configure()
        for kind in spec['types']:
            plt.close('all');log=io.StringIO()
            try:
                with contextlib.redirect_stdout(log),contextlib.redirect_stderr(log):
                    d=data(kind);x=xin(d);ret=getattr(d,'plot_'+kind)(x)
                    if 'ERROR:' in log.getvalue():raise ValueError(log.getvalue())
                    figs=[plt.figure(n) for n in plt.get_fignums()]
                    if not figs or not any(f.axes for f in figs):raise ValueError('该绘图类型未生成图像，请检查线性 / 非线性适用条件和所需输出。')
                    for i,fig in enumerate(figs):
                        if not fig.axes:continue
                        # Honor explicit appearance options supported by this
                        # GACODE reader; numerical options are never restyled.
                        style_options={key:options[key] for key in ('lx','ly','fs','color') if key in options and key in x}
                        finish(fig,native=True,overrides=style_options)
                        file=out/(kind+f'_{i+1}.pdf');fig.savefig(file,dpi=DEFAULTS['export_dpi']);pages.append((kind,file))
                    if isinstance(ret,tuple) and len(ret)==4 and ret[0] is not None:
                        cols=[np.asarray(a) for a in ret[1:] if a is not None]
                        if all(a.ndim==1 for a in cols):np.savetxt(out/(kind+'.csv'),np.column_stack(cols),delimiter=',',header=str(ret[0]));exports.append(kind+'.csv')
            except (Exception,SystemExit) as e:errors.append(kind+': '+str(e));traceback.print_exc(file=log)
            finally:logs.append(log.getvalue());plt.close('all')
    if pages:
        book=fitz.open();toc=[]
        for kind,file in pages:
            with fitz.open(file) as p:toc.append([1,kind+' / '+PLOTS[kind][0],len(book)+1]);book.insert_pdf(p)
        book.set_toc(toc);book.set_metadata({'title':'GACODE 官方工具诊断','author':'CGYRO Linear Workbench'});book.save(out/'report.pdf')
        for i,page in enumerate(book):page.get_pixmap(dpi=DEFAULTS['export_dpi']).save(out/f'page_{i+1:03d}.png')
        dump(out/'report.json',dict(id=spec['id'],pages=len(book),case_count=1,options=options,warnings=errors,sources=[provenance],kind='official'));book.close()
    (out/'official.log').write_text('\n'.join(logs),encoding='utf-8');dump(out/'provenance.json',provenance)
    dump(out/'result.json',dict(id=spec['id'],pages=len(pages),warnings=errors,exports=exports,log='\n'.join(logs)[-16000:]))

if __name__=='__main__':main(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')))
