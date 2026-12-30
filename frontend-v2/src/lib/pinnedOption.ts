/**
 * 深链带回的「已被日程淘汰」选项并入下拉（T-1355）。
 *
 * 背景：财报日历的「最近 N 期年报」与财报猎手的「最近 5 个报告期」都是按**当前日期**推导的：
 * 三个月前分享的链接里那个报告期，今天可能已经不在列表里。
 * 如果直接丢掉它，下拉会显示空白（或悄悄跳回默认期）——用户以为参数丢了，
 * 看到的数据也不是他点开链接想看的那个期。
 *
 * 两种处理方式的区别（很重要）：
 *  - 并进下拉 = 只让用户**看得见**自己被带到了哪一期，真实取数仍按该期走后端，
 *    后端无数据就如实空态，不伪造、不替换成默认期；
 *  - 丢掉 / 回落默认 = 静默换了用户的参数，属于诚实红线里的「不声不响改口径」。
 *
 * 两处调用点（EarningsCalendar / EarningsHunterPanel）共用本函数，避免各写一份将来漂移。
 */
export function pinOption<T extends string | number>(
  options: readonly T[],
  pinned?: T,
): readonly T[] {
  if (pinned === undefined || (typeof pinned === 'string' && pinned === '')) return options
  return options.includes(pinned) ? options : [pinned, ...options]
}
