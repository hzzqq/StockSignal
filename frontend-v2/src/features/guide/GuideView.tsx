import { useState } from 'react'
import { Link } from '@tanstack/react-router'
import { NAV } from '@/nav/nav'
import { Card } from '@/shared/ui/Card'
import { SectionTitle, LeadText } from '@/shared/ui/EmphasisText'

/**
 * 新手教程（/guide）—— v1 `96_新手教程.py` 的 v2 等价页面。
 *
 * 纯 UI / 引导层，不涉及任何行情数字，也不改动业务逻辑；所有说明均对应
 * 本仓已有实现，不编造功能。上手进度真实写入浏览器 localStorage，
 * 不谎称同步到账号。v1 的教学视频与 Streamlit 原生快捷键不适用 React SPA，
 * 明确说明「未移植」，不做假入口。
 */
const STORAGE_KEY = 'ss_guide_steps'

const STEPS = [
  { id: 'decision', title: '看一遍今日决策面板', to: '/decision', desc: '先理解「数据日 → 情绪 → 建议仓位」这条主线。' },
  { id: 'diagnostics', title: '确认数据源与接口状态', to: '/diagnostics', desc: '依赖是否可用、接口是否连通如实列出；数据时效在「数据与运维状态」看。默认不主动探网。' },
  { id: 'catalog', title: '逛一次 v1 功能全景', to: '/catalog', desc: '74 页全部可发现，三档状态如实标注「列出 ≠ 已实现」。' },
  { id: 'settings', title: '到设置里调好主题与密度', to: '/settings', desc: '偏好只保存在此浏览器；当前是真实后端还是开发模拟数据也在这里看。' },
] as const

/** 差异化主线（对应 v1 96 页 §1.5）：只链接 v2 真实存在的路由，缺等价页的一步如实说明。 */
const MAINLINE = [
  { step: '① 采情绪', name: '市场广度与温度', to: '/breadth', desc: '从涨跌家数、涨停/跌停、红盘占比等广度维度感受市场状态。' },
  { step: '② 出决策', name: '今日决策面板', to: '/decision', desc: '温度 + 方向 + 周期 + 事件因子收敛成「今日几成仓」建议（有上下界）。' },
  { step: '③ 验对错', name: '预测校准日志 / 决策回放', to: '/predictions', desc: '把落盘的预测与真实走势对照，看方向是否命中；历史决策可回放。' },
  // v2 暂无「仓位刻度校准」等价页，如实指向功能全景而不是编造一个链接。
  { step: '④ 校刻度', name: '仓位刻度校准', to: '/catalog', desc: 'v2 暂无等价页面，功能全景中如实标为「仅 v1」；样本不足时只观察、不采纳。' },
] as const

/**
 * 数据时效四档分发（T-1288）。判据与后端 `modules/decision.py` 的
 * `FRESH_WARN_DAYS=4` / `FRESH_STALE_DAYS=8` / `FRESHNESS_CAPS` 同一份阈值，
 * 滞后天数 = 今天 − 数据源**真实数据截止日**（自然日，含周末）。
 * 写进教程是因为「为什么这行变黄/变红」不能靠用户猜。
 */
const FRESHNESS_TIERS = [
  { status: '正常', tone: 'text-sf-ok', rule: '滞后 < 4 天', impact: '不封顶，规则算出多少就是多少' },
  { status: '偏旧', tone: 'text-sf-warn', rule: '4 ≤ 滞后 < 8 天', impact: '建议仓位最多 60%' },
  { status: '陈旧', tone: 'text-sf-danger', rule: '滞后 ≥ 8 天', impact: '建议仓位最多 40%，并在决策面板显式告警' },
  { status: '未知', tone: 'text-sf-ink-3', rule: '读不到真实截止日', impact: '不参与封顶，也绝不把整体写成「正常」' },
] as const

/**
 * 各源「截止日」的具体取法（T-1288）。与后端 `modules/data_health.py::DATA_SOURCES`
 * 注册表逐条对应，源名与 /ops 时效表完全一致（顺序也一致）。
 * 这里只写「取自哪里、怎么取」，不写本机绝对路径——运维页同样不展示路径类字段。
 */
const SOURCE_AS_OF = [
  { name: '牧羊人情绪', from: '本地历史 CSV', how: '最后一行日期' },
  { name: 'P1 事件因子', from: '跨仓同步的 P1 信号副本', how: '信号自带的 latest_date' },
  { name: '连板晋级率', from: '本地连板历史 JSON', how: '内容里的最大日期（日期键与记录 date 取最大）' },
  { name: '事件池', from: '本地事件 CSV', how: '最后一行日期' },
  { name: '市场温度缓存', from: '本地缓存库的指标表', how: '该表 date 列的最大值（不用文件修改时间）' },
  { name: '今日快照', from: '每日快照 JSON', how: 'date 字段' },
  { name: '校准回测样本', from: '预测校准日志', how: '最近一次成功打分的日期' },
] as const

/**
 * 时效链路总览（T-1292）：把「读文件 → 算滞后 → 分档 → 取最差 → 影响仓位 → 处置」
 * 串成一条，每步都对应本仓真实实现（modules/data_health.py 与 modules/decision.py），
 * 不写教程之外的自造流程。分块细节在后续三张卡里展开。
 */
const FRESHNESS_CHAIN = [
  {
    step: '读文件',
    detail: '7 个决策源各自取内容里的最新一天（CSV 末行 / JSON 日期字段 / 库内最大日期），不看文件修改时间。',
  },
  {
    step: '算滞后',
    detail: '滞后 = 今天 − 截止日（自然日）；读不到截止日就是「未知」，不补 0、不拿今天冒充。',
  },
  {
    step: '分档',
    detail: '滞后不足 4 天正常、4 到 7 天偏旧、8 天及以上陈旧；另有停更判据：同一截止日连续 5 天没推进会提前报警。',
  },
  {
    step: '取最差',
    detail: '多个源同屏时整体取最差那一档；所有源都读不到就是整体「未知」，不会因为别的源新鲜就变成正常。',
  },
  {
    step: '影响仓位',
    detail: '偏旧让建议仓位最多 60%，陈旧最多 40%，并在仓位建议旁显式告警；顶部横幅每 60 秒自检一次。',
  },
  {
    step: '处置',
    detail: '运维页「陈旧了怎么修」按命令去重给出刷新方式，人工执行后回页面点「重新检测」复核。',
  },
] as const

const GLOSSARY: { term: string; desc: string }[] = [
  { term: '红涨绿跌', desc: '交易屏的价格域配色：上涨红、下跌绿；报告与个股页另用绿涨红跌，两套语义不可混用。' },
  { term: '报告体配色', desc: '研报/个股页沿用文档习惯的绿涨红跌，与交易屏相反。' },
  { term: '归一化', desc: '把不同量纲的指标统一到起点=100 再叠加比较，避免数值大小掩盖形状差异。' },
  { term: '回测', desc: '用历史数据检验规则；项目如实披露方向命中率≈随机，价值在筛选漏斗与风控。' },
  { term: '情绪温度', desc: '由市场广度等维度合成的市场状态刻度，冰点与过热都是历史统计口径，不是买卖信号。' },
  { term: '连板梯队晋级率', desc: '连板高度结构的日度统计；离线数据缺真值的维度会被剔除，不编造。' },
  { term: '决策仓位', desc: '按规则对各因子打分后收敛出的建议仓位，已做上下界约束。' },
  { term: '互相关', desc: '两条序列形状的相似度；只描述协同/错位，非因果、非预测。' },
  { term: '停更（stalled）', desc: '同一个数据截止日连续 5 个自然日没往前推进；与按滞后天数判的「陈旧」是两条判据，停更会提前报警。' },
]

/** 常见误区（对应 v1 96 页 §4.5），措辞按 v2 真实现状校准。 */
const PITFALLS = [
  { title: '把回测命中率当成「策略领先」', desc: '方向命中率≈随机是项目如实披露的结论，不能包装成胜率优势；价值在于漏斗与风控。' },
  { title: '拿情绪温度当买卖信号', desc: '温度是历史统计刻度，只描述市场状态；冰点/过热的历史统计不等于次日必涨必跌。' },
  { title: '把互相关当因果或预测', desc: '领先-滞后矩阵只说明两条序列形状相似与错位，不构成因果，也不能预测方向。' },
  { title: '忽略派生维度的机械相关', desc: '红盘占比由涨跌平家数直接算出，它们之间的高相关部分是构造使然，不是独立发现。' },
  { title: '样本不足就下结论', desc: '刻度校准、矩阵计算都有样本下限；样本不足时只观察、不采纳，页面会如实列出被剔除项。' },
  { title: '混用两套涨跌配色', desc: '交易屏红涨绿跌、报告体绿涨红跌；强弱信号灯又是另一套语义，别按颜色直觉推断涨跌。' },
]

const FAQ: { q: string; a: string }[] = [
  { q: 'v2 和 v1 是什么关系？', a: 'v2 是新的 React 前端。功能全景把 v1 的 74 页全部纳入可发现入口，并如实分成「已实现 / 关联数据 / 仅 v1」三档，列出不等于已实现。' },
  { q: '为什么有些数据是空的或显示「—」？', a: '取不到就显示空或「—」，绝不补 0、绝不拿当前日期冒充数据日。缺失字段会逐项独立降级。' },
  { q: '文件今天刚写过，为什么某个源还显示「陈旧」？', a: '时效看的是数据内容里的最新一天，不是文件的修改时间：同一批文件常被无关写入触碰，今天改过、内容仍停在上周就照样判陈旧。只有内容日期读不出来时才退回修改时间，并在日志里留 warning。' },
  { q: '开发模拟数据（MSW）是什么？', a: '开发态可用夹具模拟响应；设置页会显示当前模式，检测页与数据浏览器也会标注模拟结果，不代表真实后端数据。' },
  { q: '接口检测的探测结果可信吗？', a: '默认零网络、不发真实探测；点「重新探测」才会逐源检查，失败项独立降级并如实显示。需参数的端点不会被误判为故障。' },
  { q: '设置会同步到我的账号吗？', a: '不会。主题、密度与 v1 地址只写入本浏览器 localStorage，不写后端，也不谎称已同步。' },
  { q: '新手教程和 v1 完全一样吗？', a: '四步上手、模块导览、术语表、常见问题、差异化主线、常见误区、数据时效四档分发都已移植（时效一段按 v2 现口径补写）；v1 的教学视频与 Streamlit 原生快捷键不适用于 React 单页应用，未移植，也不放假入口。' },
]

function readDone(): string[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    const parsed: unknown = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed)
      ? parsed.filter((x): x is string => typeof x === 'string')
      : []
  } catch {
    return []
  }
}

export function GuideView() {
  const [done, setDone] = useState<string[]>(readDone)
  const [faqQuery, setFaqQuery] = useState('')
  const pct = Math.round((done.length / STEPS.length) * 100)
  const faqs = FAQ.filter((f) =>
    `${f.q} ${f.a}`.toLowerCase().includes(faqQuery.trim().toLowerCase()),
  )

  function toggle(id: string) {
    const next = done.includes(id) ? done.filter((x) => x !== id) : [...done, id]
    setDone(next)
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
    } catch {
      // 隐私模式 / 存储被禁用：勾选仍在本会话内生效，不谎报已持久化
    }
  }

  return (
    <div className="flow">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SectionTitle as="h1">新手教程</SectionTitle>
        <span className="text-label text-sf-ink-3">5 分钟上手 · 进度保存在此浏览器</span>
      </div>

      <Card title="四步上手" right={<span className="text-label text-sf-ink-3 tabular-nums">{done.length} / {STEPS.length} · {pct}%</span>}>
        <div className="flow">
          <div role="progressbar" aria-label="上手进度" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}
            className="h-1.5 w-full rounded-tile bg-sf-surface-2 overflow-hidden">
            <div className="h-full bg-sf-accent" style={{ width: `${pct}%` }} />
          </div>
          {STEPS.map((s) => (
            <label key={s.id} className="flex flex-wrap items-start gap-3 py-1.5 text-body text-sf-ink-2">
              <input
                type="checkbox"
                checked={done.includes(s.id)}
                onChange={() => toggle(s.id)}
                aria-label={s.title}
                className="mt-1"
              />
              <span className="min-w-[10rem] text-sf-ink">{s.title}</span>
              <span className="flex-1 text-label text-sf-ink-3">{s.desc}</span>
              <Link to={s.to} className="text-label text-sf-accent hover:underline">前往 →</Link>
            </label>
          ))}
        </div>
      </Card>

      <Card title="差异化主线速览" right={<span className="text-label text-sf-ink-3">情绪 → 决策 → 验对错 → 校刻度</span>}>
        <div className="flow">
          <p className="m-0 text-label text-sf-ink-3">
            看盘、选股、回测是通用能力；本项目真正的差异是「把建议记下来、用真实走势打分、再反推规则」这条闭环。
          </p>
          {MAINLINE.map((m) => (
            <div key={m.step} className="flex flex-wrap items-start gap-3 py-1">
              <span className="w-20 shrink-0 text-body text-sf-ink">{m.step}</span>
              <span className="min-w-[9rem] text-body text-sf-ink-2">{m.name}</span>
              <span className="flex-1 text-label text-sf-ink-3">{m.desc}</span>
              <Link to={m.to} className="text-label text-sf-accent hover:underline">前往 →</Link>
            </div>
          ))}
        </div>
      </Card>

      <Card
        title="从文件到仓位：一条链路"
        right={<span className="text-label text-sf-ink-3">六步串起来</span>}
      >
        <div className="flow">
          <p className="m-0 text-body text-sf-ink-2">
            下面几张卡分别讲分档、取数、停更处置与等待预期。先用六步把整条链路串一遍——
            每一环都对应本仓真实实现，知道断在哪一步，才知道该看哪个页面。
          </p>
          <ol className="m-0 pl-5 text-label text-sf-ink-2 flow">
            {FRESHNESS_CHAIN.map((c) => (
              <li key={c.step}>
                <span className="text-sf-ink">{c.step}</span>：{c.detail}
              </li>
            ))}
          </ol>
        </div>
      </Card>

      <Card
        title="数据时效怎么分发"
        right={<span className="text-label text-sf-ink-3">判据与决策层同一份阈值</span>}
      >
        <div className="flow">
          <p className="m-0 text-body text-sf-ink-2">
            每个决策数据源各自取自身的真实数据截止日（CSV 末行日期、JSON 日期字段、库内最大日期），
            滞后天数 = 今天 − 截止日（自然日）。不看文件修改时间，也不拿「页面打开时刻」冒充数据日。
          </p>
          <div className="overflow-x-auto">
            <table className="cat-table w-full text-body border-collapse">
              <caption className="sr-only">数据时效四档：状态、滞后天数判据与对建议仓位的影响</caption>
              <thead>
                <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                  <th scope="col" className="text-left py-1.5 pr-3 font-normal">状态</th>
                  <th scope="col" className="text-left py-1.5 pr-3 font-normal">滞后天数判据</th>
                  <th scope="col" className="text-left py-1.5 font-normal">对建议仓位的影响</th>
                </tr>
              </thead>
              <tbody className="text-sf-ink-2">
                {FRESHNESS_TIERS.map((t) => (
                  <tr key={t.status} className="border-b border-sf-line last:border-0 hover:bg-sf-surface-2">
                    <td className={`py-1.5 pr-3 whitespace-nowrap ${t.tone}`}>{t.status}</td>
                    <td className="py-1.5 pr-3 tabular-nums">{t.rule}</td>
                    <td className="py-1.5">{t.impact}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="m-0 text-label text-sf-ink-3">
            为什么门槛是 4 和 8：周五收盘到周一查看是 3 个自然日，属正常周末间隔，所以不足 4 天仍算正常；
            到 8 天等于跨了一整周还没更新。多个源同屏时，整体状态取「最差的那一档」，不取平均；
            所有源都读不到日期时整体是「未知」，不会因为别的源新鲜就被洗成「正常」。
          </p>
          <p className="m-0 text-label text-sf-ink-3">
            逐源明细在 <Link to="/ops" className="text-sf-accent hover:underline">数据与运维状态</Link> 的「数据源时效」里看；
            <Link to="/diagnostics" className="text-sf-accent hover:underline">数据源与接口检测</Link> 只回答「依赖能不能用、接口通不通」（主动探测、默认零网络），两件事别混。
            这里的绿/黄/红是状态语义，与交易屏 A 股红涨绿跌的配色无关；截止日读不到就显示「—」，不补 0。
          </p>
        </div>
      </Card>

      <Card
        title="每个源的截止日从哪来"
        right={<span className="text-label text-sf-ink-3">与运维页逐源表一一对应</span>}
      >
        <div className="flow">
          <p className="m-0 text-body text-sf-ink-2">
            一句话：时效看的不是「文件什么时候被改过」，而是「数据内容里写着的最新一天」。
            所以同一个文件今天被重写过，只要里面最后一天还是上周，它照样判陈旧。
          </p>
          <div className="overflow-x-auto">
            <table className="cat-table w-full text-body border-collapse">
              <caption className="sr-only">各决策数据源的数据截止日取自哪里、怎么取</caption>
              <thead>
                <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                  <th scope="col" className="text-left py-1.5 pr-3 font-normal">数据源</th>
                  <th scope="col" className="text-left py-1.5 pr-3 font-normal">截止日取自</th>
                  <th scope="col" className="text-left py-1.5 font-normal">怎么取</th>
                </tr>
              </thead>
              <tbody className="text-sf-ink-2">
                {SOURCE_AS_OF.map((s) => (
                  <tr key={s.name} className="border-b border-sf-line last:border-0 hover:bg-sf-surface-2">
                    <td className="py-1.5 pr-3 text-sf-ink whitespace-nowrap">{s.name}</td>
                    <td className="py-1.5 pr-3">{s.from}</td>
                    <td className="py-1.5 text-sf-ink-3">{s.how}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ul className="m-0 list-none p-0 flow">
            <li className="text-label text-sf-ink-3">
              内容日期读不出来时，才退回文件修改时间，并留一条 warning 日志。为什么不能直接用修改时间：
              同一个缓存库还被健康观测表高频写入，修改时间几乎天天是「今天」，直接拿来判定会造出假新鲜。
            </li>
            <li className="text-label text-sf-ink-3">
              单个源取不到日期只会让它自己变「未知」，不影响其它源的判定；但整体状态照旧取最差档，
              所以一个源读不出不会把整页洗成绿色。
            </li>
            <li className="text-label text-sf-ink-3">
              校准回测样本不是当天的行情输入，它记录预测日志里最近一次被真实走势打分的日期；
              它陈旧说明「决策有没有在被验证」这件事停摆了，因此和数据源同样入表。
            </li>
          </ul>
        </div>
      </Card>

      <Card
        title="停更与陈旧了怎么修"
        right={<span className="text-label text-sf-ink-3">判定之后做什么</span>}
      >
        <div className="flow">
          <p className="m-0 text-body text-sf-ink-2">
            时效表只回答「新不新」，它下面还有一块「陈旧了怎么修」回答「怎么办」。触发处置的有两条判据：
            一是陈旧（截止日距今 ≥ 8 天），二是停更（同一个截止日连续 5 个自然日没往前推进）。
            停更会提前报警——滞后可能只有 5 天，但源其实已经卡住了，等它滚到陈旧再处理就是拿旧数据做决策。
          </p>
          <div className="flow">
            <div className="text-body text-sf-ink">处置三步</div>
            <ol className="m-0 pl-5 text-label text-sf-ink-2 flow">
              <li>在「数据源时效」表确认是哪个源、哪一档（正常 / 偏旧 / 陈旧 / 未知）。</li>
              <li>
                看下方「陈旧了怎么修」：一条命令可能覆盖多个源；标「需联网」的本仓可直接执行，
                标「跨仓数据」的只有副本在本仓、源头在独立仓库。
              </li>
              <li>手动执行命令后回到页面点「重新检测」，用真实截止日复核，而不是默认已经修好。</li>
            </ol>
          </div>
          <p className="m-0 text-label text-sf-ink-3">
            页面只展示命令、不代跑：这些命令会联网抓数或写盘，必须由人确认。
            没有陈旧源时显示「无需刷新」；后端算不出刷新计划时显示「不可得」——两者不是一回事，
            后者不代表数据没问题。
          </p>
          <p className="m-0 text-label text-sf-ink-3">
            决策侧联动：偏旧会让建议仓位最多 60%，陈旧最多 40%；页面顶部横幅会同时给出下一步
            （先手动跑一次每日快照，再看运维页）。横幅同样只给命令，不自动执行。
          </p>
        </div>
      </Card>

      <Card
        title="刷新后多久能看到变化"
        right={<span className="text-label text-sf-ink-3">预期管理与等待上限</span>}
      >
        <div className="flow">
          <p className="m-0 text-body text-sf-ink-2">
            跑完刷新命令不等于「页面立刻变绿」，中间有三层延迟。分清哪一层的等待是正常的，
            才不会把「源端还没有数据」误判成「刷新失败」。
          </p>
          <div className="overflow-x-auto">
            <table className="cat-table w-full text-body border-collapse">
              <caption className="sr-only">刷新命令执行后，数据落盘、运维页时效表与决策面板各自何时更新</caption>
              <thead>
                <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                  <th scope="col" className="text-left py-1.5 pr-3 font-normal">阶段</th>
                  <th scope="col" className="text-left py-1.5 pr-3 font-normal">时机</th>
                  <th scope="col" className="text-left py-1.5 font-normal">你能看到什么</th>
                </tr>
              </thead>
              <tbody className="text-sf-ink-2">
                <tr className="border-b border-sf-line">
                  <td className="py-1.5 pr-3 whitespace-nowrap">命令执行完</td>
                  <td className="py-1.5 pr-3">终端返回提示符</td>
                  <td className="py-1.5">
                    数据文件已落盘；单条命令通常数十秒到几分钟，联网抓取遇到源限流会更久
                  </td>
                </tr>
                <tr className="border-b border-sf-line">
                  <td className="py-1.5 pr-3 whitespace-nowrap">运维页时效表</td>
                  <td className="py-1.5 pr-3">点「重新检测」后立即</td>
                  <td className="py-1.5">
                    时效查询本身不缓存，后端每次都实时读文件，点一次就重新算截止日与滞后
                  </td>
                </tr>
                <tr className="last:border-0">
                  <td className="py-1.5 pr-3 whitespace-nowrap">决策面板与顶部横幅</td>
                  <td className="py-1.5 pr-3">最长 5 分钟内</td>
                  <td className="py-1.5">
                    后端对行情与情绪类数据有 15 秒到 5 分钟的缓存；顶部横幅每 60 秒自动重新检测一次
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div className="flow">
            <div className="text-body text-sf-ink">以下情况不算刷新失败</div>
            <ul className="m-0 pl-5 text-label text-sf-ink-2 flow">
              <li>盘中、周末或节假日刷新：源端还没有当天收盘数据，截止日仍停在最后一个交易日。</li>
              <li>命令覆盖多个源：一条命令跑完要确认它覆盖的每个源都推进了，只看一个源容易漏。</li>
              <li>刚跑完页面没变：先点「重新检测」，不要反复重跑命令——真实行情接口会限流，越跑越慢。</li>
            </ul>
          </div>
          <p className="m-0 text-label text-sf-ink-3">
            判断到底成没成，看两处：命令输出里有没有失败原因；时效表里该源的截止日与滞后又没有变化。
            只有「无需刷新」这一句提示，不能证明你刚跑的那条命令已经成功。
          </p>
        </div>
      </Card>

      <Card title="模块导览" right={<span className="text-label text-sf-ink-3">与左侧导航同源</span>}>
        <div className="flow">
          {NAV.map((g) => (
            <div key={g.group} className="flex flex-wrap items-start gap-3">
              <span className="w-24 shrink-0 text-label text-sf-ink-3">{g.group}</span>
              <div className="flex flex-1 flex-wrap gap-x-4 gap-y-1">
                {g.items.map((it) => (
                  <Link key={it.to} to={it.to} className="text-body text-sf-accent hover:underline">
                    {it.label}
                  </Link>
                ))}
              </div>
            </div>
          ))}
        </div>
      </Card>

      <Card title="术语表">
        <div className="overflow-x-auto">
          <table className="cat-table w-full text-body border-collapse">
            <caption className="sr-only">常用术语说明</caption>
            <thead>
              <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                <th scope="col" className="text-left py-1.5 pr-3 font-normal">术语</th>
                <th scope="col" className="text-left py-1.5 font-normal">说明</th>
              </tr>
            </thead>
            <tbody className="text-sf-ink-2">
              {GLOSSARY.map((g) => (
                <tr key={g.term} className="border-b border-sf-line last:border-0 hover:bg-sf-surface-2">
                  <td className="py-1.5 pr-3 text-sf-ink whitespace-nowrap">{g.term}</td>
                  <td className="py-1.5">{g.desc}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="常见误区" right={<span className="text-label text-sf-ink-3">共 {PITFALLS.length} 条</span>}>
        <ul className="m-0 list-none p-0 flow">
          {PITFALLS.map((p) => (
            <li key={p.title} className="border-b border-sf-line last:border-0 py-1.5">
              <div className="text-body text-sf-ink">⚠️ {p.title}</div>
              <div className="text-label text-sf-ink-3">{p.desc}</div>
            </li>
          ))}
        </ul>
      </Card>

      <Card title="常见问题" right={<span className="text-label text-sf-ink-3">共 {faqs.length} 条</span>}>
        <div className="flow">
          <input
            type="search"
            aria-label="搜索常见问题"
            value={faqQuery}
            onChange={(e) => setFaqQuery(e.target.value)}
            placeholder="输入关键词筛选"
            className="rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink"
          />
          {faqs.length === 0 ? (
            <p role="status" className="text-body text-sf-ink-3">没有匹配的问题，请换个关键词。</p>
          ) : (
            faqs.map((f) => (
              <details key={f.q} className="border-b border-sf-line last:border-0 py-2">
                <summary className="text-body text-sf-ink cursor-pointer">{f.q}</summary>
                <p className="text-label text-sf-ink-2 mt-2">{f.a}</p>
              </details>
            ))
          )}
        </div>
      </Card>

      <p className="text-label text-sf-ink-3">
        {`与 v1 的差异：教学视频与 Streamlit 原生快捷键说明未移植（React 单页应用不适用），不做假入口； `}
        <LeadText>上手进度只写此浏览器的 localStorage，不跨设备、不写账号</LeadText>
        {`。`}
      </p>
    </div>
  )
}
