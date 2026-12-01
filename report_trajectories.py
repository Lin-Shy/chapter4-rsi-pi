"""Report every proposal, its actual parent, acceptance, and independent outcome."""
from trajectories_study import OUT,HOME,ARMS,read,sha,plan,policy_id


def main():
    p=plan()
    g=read(OUT/"independent-grades.json")
    versions=read(OUT/"versions.json")
    assert g["lock_sha256"]==sha(OUT/"versions.json")
    assert g["seal_sha256"]==sha(OUT/"trajectories-results-seal.json")
    for f,h in read(OUT/"trajectories-results-seal.json")["files"].items():
        assert sha(OUT/"trajectories-results"/f)==h
    rows=[]
    for track in ("A","B"):
        parent_arm="parent"
        for n in (1,2):
            arm=track+str(n)
            d=read(OUT/"events"/f"{track}-round{n}-decision.json")
            assert d["parent"]==versions["policies"][parent_arm]
            assert d["candidate"]==versions["policies"][arm]
            dev={a:sum(read(OUT/"events"/f"{track}-round{n}-gate{j}-{a}.json")["success"] for j in (0,1))
                 for a in ("parent","candidate")}
            before,after=g["groups"][parent_arm]["task_passes"],g["groups"][arm]["task_passes"]
            rows.append("| "+" | ".join(map(str,[arm,parent_arm,f'{dev["parent"]}/2',f'{dev["candidate"]}/2',
                                                 "接受" if d["accepted"] else "拒绝",f"{before}/4",f"{after}/4",after-before]))+" |")
            if d["accepted"]:
                parent_arm=arm
        assert versions["deployed"][track+"2"]==parent_arm
    responses=[read(f) for f in OUT.glob("*/calls/*.response.json")]
    requests=list(OUT.glob("*/calls/*.request.json"))
    missing=[str(f.relative_to(OUT)) for f in requests if not f.with_name(f.name.replace(".request.",".response.")).exists()]
    assert len(requests)==84 and len(responses)==83 and len(missing)==1
    usage={k:sum((r.get("usage") or {}).get(k,0) for r in responses) for k in ("input","cacheRead","output")}
    task_rows=[]
    for arm in ARMS:
        group=g["groups"][arm]
        assert group["task_passes"]==sum(all(f.values()) for f in group["task_fields"].values())
        for key in group["task_fields"]:
            for stage in ("draft","final"):
                req=read(OUT/"evaluation/calls"/f"{key}-{arm}-{stage}.request.json")
                assert req["system"]==versions["policies"][arm]["task"]
        task_rows.append("| "+arm+" | "+str(group["task_passes"])+"/4 |")
    text=f"""# 两条独立历史轨迹的全候选评价

2026-11-22，使用84/100次请求，开发44、独立评价40。83份响应已保存。中断导致B第二轮一个父版门槛最终响应缺失，按失败完整计入，不重发；恢复复用原请求与已有响应。已收到响应的普通输入{usage['input']} tokens、缓存{usage['cacheRead']} tokens、输出{usage['output']} tokens，缺失响应的服务用量及实际费用未知。

两条轨迹从同一原父版开始，各运行两轮，开发输入、预算、v3循环和准入规则相同，提案及反馈历史不共享。A完整运行后执行B，时间顺序和服务波动限制统计独立性。四个候选无论接受或拒绝，均在版本锁后接受全量独立评价，成绩不反馈给开发决定。

| 候选 | 真实父版 | 开发父版完整 | 开发候选完整 | 决定 | 独立父版完整 | 独立候选完整 | 净差（源） |
| --- | --- | --- | --- | --- | --- | --- | --- |
{chr(10).join(rows)}

B第二轮开发父版计数包含上述缺失响应，不能将该轮观察增益单独解释为能力改进。A第一轮虽新增完整交付，却丢失原正确字段，按共同保持门槛拒绝；A第二轮满足增益与保持而接受。B两轮均未满足保持条件，最终保留起点。

A第一轮出现一个门槛改善及另一个门槛退化，完整交付总数仍为1/2。两轨迹第一轮均拒绝，因此本批第二轮均从共同起点继续；A2在最后一轮接受，本批没有再执行其下一轮改进。真实接受后进入下一轮的证据仍由consistent50提供。

| 检查点 | 独立完整交付 |
| --- | --- |
{chr(10).join(task_rows)}

独立题包有四个新物理源，称重和流量各两个，每源一视图。五检查点的20份交件不作为20个独立问题。四个提案属于两条轨迹，轨迹内存在承接依赖，不能作为四条独立学习轨迹。此小样本提供接受与拒绝候选的观察案例，无法估计真实误收率、误拒率或一般递归学习效应。

唯一获接受的A2由开发1/2提升至2/2，但独立表现为2/4，低于共同父版3/4。拒绝候选A1和B2与父版相同，B1较低。这是接受决定与单次独立表现不一致的观察，不能把单波负差直接认作稳定能力退化。最终部署A为A2、B为起点，独立交付分别2/4和3/4。

旧20源的暴露身份保留，未用于本批开发或独立评价。全部20份最终交件及40条资格判断先封存再由维护侧评分；版本、真实父子关系、交件散列与实际任务请求均已核对。开发和评价可离线重放。

[事前方案](TRAJECTORIES_PROTOCOL.md) · [独立评分](evidence/trajectories100-20261122/independent-grades.json) · [全部事件](evidence/trajectories100-20261122/events/)

离线复核使用python -B trajectories_study.py audit-dev、python -B trajectories_study.py audit-eval、python -B report_trajectories.py。
"""
    (HOME/"TRAJECTORIES_RESULTS.md").write_text(text,encoding="utf8")
    print("\n".join(rows))
    print("\n".join(task_rows))


if __name__=="__main__":
    main()
