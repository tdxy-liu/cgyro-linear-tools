"""Validated values shared by planning, transport and the desktop."""
from dataclasses import asdict, dataclass
import math
import re


@dataclass(frozen=True)
class ResourceConfig:
    partition: str
    threads: int
    memory_gb: int | None
    hours: int
    parallel: int

    @classmethod
    def from_mapping(cls, values):
        partition = str(values.get('partition', ''))
        if not re.fullmatch(r'[A-Za-z0-9_-]+', partition):
            raise ValueError('无效分区名')
        checked = {'partition': partition}
        for key, maximum in [('threads', 128), ('memory_gb', 1024), ('hours', 168), ('parallel', 128)]:
            if key=='memory_gb' and values.get(key) in (None,'default'):
                checked[key]=None
                continue
            try:
                value = float(values[key])
            except (KeyError, TypeError, ValueError):
                raise ValueError('无效资源配置：' + key) from None
            if not math.isfinite(value) or not 1 <= value <= maximum or int(value) != value:
                raise ValueError('无效资源配置：' + key)
            checked[key] = int(value)
        return cls(**checked)

    def to_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class SubmissionReceipt:
    job_id: str
    root: str
    case_count: int

    @classmethod
    def for_project(cls, values, manifest):
        job_id = str(values.get('job_id', ''))
        if (not re.fullmatch(r'[0-9]+', job_id)
                or values.get('root') != manifest['remote_root']
                or values.get('case_count') != len(manifest['cases'])):
            raise ValueError('提交回执与项目不匹配，请检查作业状态。')
        return cls(job_id, values['root'], values['case_count'])

    def to_dict(self):
        return asdict(self)
