# 80 次批次维护侧交接

六轮开发结束并生成 RUN/versions.json 和 pre-run-version-lock.json 后，维护侧独立核对两条版本链。放行凭据位置以本目录的 permit-handoff.json 为准。每槽一个文件，按其中的目录和两位槽号取路径，仅将路径经标准输入传给 paired80.py slot。凭据留在宿主侧。

36 条结案后请在本目录的 RUN 生成 results-seal.json，保留并记录清单摘要。维护侧核对封存清单、版本锁、调用和交件的关联后，统一将逐字段评分写到本目录 independent-grades.json。正式发布前不返回逐槽分数。
