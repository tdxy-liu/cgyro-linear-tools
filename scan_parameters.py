"""Deterministic scan values, following CGYRO_TGLF_scan 1.24.73 semantics."""
from pathlib import Path
import ast
import itertools
import json
import math
import re
from decimal import Decimal

HERE = Path(__file__).resolve().parent
REFERENCE = json.loads((HERE/'assets/scan_parameters_1.24.73.json').read_text(encoding='utf-8'))
GROUPS = {'全部参数':'all','时间与收敛':'time','网格与速度空间':'grid','场与碰撞':'model',
          '数值耗散与算法':'algorithm','平衡与剪切':'geometry','输出选项':'output',
          '粒子温度与梯度':'species','其他参数':'other'}
MODES = {'列表 / 表达式':'list','实际值范围':'range','原值倍数':'factor','沿用输入':'original'}
KY_MODES = {'列表 / 表达式':'list','线性范围':'range','对数范围':'log','沿用输入':'original'}
MAX_VALUES = 10000
OUTPUT_KEYS = {'H_PRINT_FLAG','FIELD_PRINT_FLAG','THETA_PLOT','HIPREC_FLAG'}


def number(raw):
    if isinstance(raw,bool):raise ValueError('请填写数值，不能使用布尔值')
    value=float(str(raw).replace('D','e').replace('d','e'))
    if not math.isfinite(value):raise ValueError('参数必须是有限数值')
    return int(value) if value.is_integer() else value


def parser_defaults(path):
    """Read declarations without executing the parser or any input file."""
    tree=ast.parse(Path(path).read_text(encoding='utf-8-sig'));constants={};result={}
    for node in tree.body:
        if isinstance(node,ast.Assign) and isinstance(node.value,ast.Constant):
            for target in node.targets:
                if isinstance(target,ast.Name):constants[target.id]=node.value.value
        if not isinstance(node,ast.Expr) or not isinstance(node.value,ast.Call):continue
        call=node.value
        if not isinstance(call.func,ast.Attribute) or call.func.attr!='add' or len(call.args)<2:continue
        key,raw=ast.literal_eval(call.args[0]),ast.literal_eval(call.args[1]);count=None
        for kw in call.keywords:
            if kw.arg=='n':count=constants[kw.value.id] if isinstance(kw.value,ast.Name) else ast.literal_eval(kw.value)
        for name in ([key] if count is None else [f'{key}_{i}' for i in range(1,int(count)+1)]):result[name]=number(raw)
    if not result:raise ValueError('参数解析器没有可识别的默认参数声明')
    return result


def managed(name):
    return name in {'KY','NONLINEAR_FLAG','N_TOROIDAL','N_SPECIES'} or bool(re.fullmatch(r'(MASS|Z|DENS|DLNNDR)_\d+',name))


def catalog(defaults,source):
    result={}
    for name in defaults:
        if managed(name) or name.startswith(('FULL_T','TRIAD_','NL_')):continue
        spec=dict(REFERENCE['fields'].get(name,{}))
        spec.setdefault('label','输入参数');spec.setdefault('group','other')
        spec.setdefault('kind','int' if name.startswith('N_') or name.endswith(('_FLAG','_MODEL','_METHOD','_MODE','_STEP')) else 'float')
        spec.setdefault('positive',False);spec['original']=source.get(name,defaults[name])
        result[name]=spec
    return result


def parameter_value(name,raw,fields):
    value=number(raw)
    spec=fields[name]
    if spec['kind']=='int' and int(value)!=value:raise ValueError(name+' 必须为整数，不能通过取整生成网格')
    if spec.get('positive') and value<=0:raise ValueError(name+' 必须大于零')
    if name in {'NU_EE','NU_EE_SCALE','BETAE_UNIT','BETAE_UNIT_SCALE'} and value<0:raise ValueError(name+' 不能为负数')
    if name=='N_XI' and (value<2 or value%2):raise ValueError('N_XI 必须为正偶数；与 N_ENERGY 独立')
    if name=='N_FIELD' and value not in (1,2,3):raise ValueError('N_FIELD 必须为 1、2 或 3')
    if name=='HIPREC_FLAG' and value not in (0,1):raise ValueError('HIPREC_FLAG 必须为 0 或 1')
    if name=='Z_EFF_METHOD' and value not in (1,2):raise ValueError('Z_EFF_METHOD 必须为 1 或 2')
    if name=='Z_EFF' and value<1:raise ValueError('Z_EFF 必须不小于 1')
    if name=='DELTA_T_METHOD' and value not in (0,1,2,3):raise ValueError('DELTA_T_METHOD 必须为 0–3')
    return value


def range_values(start,end,count,log=False):
    start,end,count=number(start),number(end),number(count)
    if int(count)!=count or not 1<=count<=MAX_VALUES:raise ValueError('点数必须为 1–10000 的整数')
    if log and min(start,end)<=0:raise ValueError('对数范围的端点必须大于零')
    if count==1:return [start]
    if log:
        values=[math.exp(math.log(start)+(math.log(end)-math.log(start))*i/(count-1)) for i in range(count)]
    else:
        a,b=Decimal(str(start)),Decimal(str(end))
        values=[number(a+(b-a)*Decimal(i)/Decimal(count-1)) for i in range(count)]
    values[0],values[-1]=start,end
    return values


def list_values(text):
    """A small numeric grammar, never eval: lists and np.*space/arange only."""
    if not isinstance(text,str):
        values=text if isinstance(text,(list,tuple)) else [text]
        if not 1<=len(values)<=MAX_VALUES:raise ValueError('列表需包含 1–10000 个数值')
        return [number(v) for v in values]
    text=text.strip().replace('，',',')
    text=re.sub(r'(?<=\d)[dD](?=[+-]?\d)','e',text)
    if len(text)>100000:raise ValueError('取值表达式过长')
    try:tree=ast.parse(text,mode='eval')
    except SyntaxError as e:raise ValueError('请填数值列表或 np.linspace / np.logspace / np.arange 表达式') from e
    if sum(1 for _ in ast.walk(tree))>30000:raise ValueError('取值表达式过长')
    def visit(node):
        if isinstance(node,ast.Constant):return number(node.value)
        if isinstance(node,(ast.List,ast.Tuple)):return [visit(x) for x in node.elts]
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)):
            return number(visit(node.operand)*(1 if isinstance(node.op,ast.UAdd) else -1))
        if isinstance(node,ast.BinOp) and isinstance(node.op,(ast.Add,ast.Sub,ast.Mult,ast.Div)):
            a,b=number(visit(node.left)),number(visit(node.right))
            if isinstance(node.op,ast.Add):return number(a+b)
            if isinstance(node.op,ast.Sub):return number(a-b)
            if isinstance(node.op,ast.Mult):return number(a*b)
            return number(a/b)
        if isinstance(node,ast.Call) and not node.keywords:
            f=node.func
            name=f.id if isinstance(f,ast.Name) else f.attr if isinstance(f,ast.Attribute) and isinstance(f.value,ast.Name) and f.value.id=='np' else ''
            args=[number(visit(a)) for a in node.args]
            if name in ('linspace','logspace') and len(args)==3:
                if name=='logspace':
                    if max(abs(args[0]),abs(args[1]))>300:raise ValueError('对数指数超出支持范围')
                    return range_values(10.**args[0],10.**args[1],args[2],True)
                return range_values(*args)
            if name=='arange' and 1<=len(args)<=3:
                a,b,s=(0,args[0],1) if len(args)==1 else (args[0],args[1],args[2] if len(args)==3 else 1)
                a,b,s=map(lambda x:Decimal(str(x)),(a,b,s))
                if not s:raise ValueError('arange 步长不能为零')
                count=math.ceil((b-a)/s)
                if not 1<=count<=MAX_VALUES:raise ValueError('arange 的点数需在 1–10000 之间')
                return [number(a+s*i) for i in range(count)]
        raise ValueError('仅支持数值列表、基本四则运算和 np.linspace / np.logspace / np.arange')
    try:value=visit(tree.body)
    except (TypeError,OverflowError,ZeroDivisionError,RecursionError) as e:raise ValueError('取值表达式无效') from e
    return list_values(value)


def values(spec,name,source,fields):
    mode=spec.get('mode','list');original=source[name]
    if mode=='list':raw=list_values(spec.get('values',''))
    elif mode in ('range','log','factor'):
        if mode=='log' and name!='KY':raise ValueError('参数轴请选择列表、范围、倍数或沿用输入')
        raw=range_values(spec['start'],spec['end'],spec['count'],mode=='log')
        if mode=='factor':
            if original==0:raise ValueError(name+' 原值为零，请直接填写实际值')
            raw=[number(Decimal(str(original))*Decimal(str(x))) for x in raw]
    elif mode=='original':raw=[original]
    else:raise ValueError('未知取值方式：'+str(mode))
    output=[parameter_value(name,x,fields) for x in raw]
    if name=='KY' and any(x<=0 for x in output):raise ValueError('KY 必须大于零')
    if len(set(output))!=len(output):raise ValueError(name+' 取值重复，请检查列表或范围')
    return output


def resolve(source,defaults,scan,diagnostics='input'):
    """Return the exact point table used by both preview and plan()."""
    base=dict(defaults,**source);fields=catalog(defaults,source)
    fields['KY']=dict(kind='float',positive=True)
    groups=scan.get('axes',[])
    if not isinstance(groups,list) or len(groups)>3:raise ValueError('独立参数轴数量为 0–3；KY 单独设置')
    fixed=scan.get('fixed',{});names=set();axis_rows=[];display={}
    for group in groups:
        members=[group]+group.get('linked',[]);rows=None
        for item in members:
            name=item.get('name','')
            if name not in fields or name=='KY':raise ValueError('当前解析器不支持扫描参数：'+name)
            if name in names:raise ValueError('扫描参数重复：'+name)
            names.add(name)
            vals=values(item,name,base,fields);display[name]=vals
            if rows is None:rows=[{} for _ in vals]
            if len(rows)!=len(vals):raise ValueError(name+' 联动值必须与同轴主参数等长')
            for row,value in zip(rows,vals):row[name]=value
        axis_rows.append(rows)
    if set(fixed)&names:raise ValueError('参数不能同时设为固定值和扫描轴：'+', '.join(sorted(set(fixed)&names)))
    for name,raw in fixed.items():
        if name not in fields or name=='KY':raise ValueError('当前解析器不支持固定参数：'+name)
        base[name]=parameter_value(name,raw,fields)
    if diagnostics!='input' and OUTPUT_KEYS & (names|set(fixed)):
        raise ValueError('修改输出参数时，请将诊断输出选为“沿用输入 / 固定参数”')
    ky=values(scan.get('ky',dict(mode='original')),'KY',base,fields)
    scale=bool(scan.get('scale_time_with_ky',False))
    if scale and names&{'DELTA_T','MAX_TIME'}:raise ValueError('扫描时间参数时请关闭按 ky 缩放时间')
    count=len(ky)*math.prod(len(x) for x in axis_rows)
    if count>2000:raise ValueError('单项目最多 2000 个算例，请拆分扫描')
    points=[]
    for combo in itertools.product(*axis_rows):
        for kval in ky:
            change={name:base[name] for name in fixed};change['KY']=kval
            for item in combo:change.update(item)
            cfg=dict(base,**change)
            if ('Z_EFF' in names|set(fixed) or cfg.get('Z_EFF_METHOD')==1):
                if cfg.get('Z_EFF_METHOD')!=1 or cfg.get('COLLISION_MODEL') not in (1,5):
                    raise ValueError('指定 Z_EFF 需要 Z_EFF_METHOD=1 且 COLLISION_MODEL=1 或 5')
            if scale and kval>1:
                for key in ('DELTA_T','MAX_TIME'):change[key]=base[key]/kval
            points.append(change)
    return dict(points=points,axes=dict(KY=ky,**display),fixed={k:base[k] for k in fixed},count=count,
                definition=scan,reference=REFERENCE['reference'])
