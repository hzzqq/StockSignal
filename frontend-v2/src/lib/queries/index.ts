/**
 * 查询层统一出口（P2-7：按领域拆分目录）。
 *
 * 目录结构：
 *   - core.ts           只读查询（日快照 / 广度 / 个股 / 事件等）
 *   - alerts.ts         价格预警与市场告警读写
 *   - breadth.ts        广度分化 / 温度回测
 *   - community.ts      社区与账号
 *   - dashboard.ts      看板偏好写
 *   - earnings.ts       财报猎手
 *   - patternPaper.ts   形态扫描 / 模拟账本
 *   - review.ts         复盘笔记与图片上传
 *   - screener.ts       自然语言选股执行
 *   - userCollections.ts 自选 / 垃圾股 / 用户评分
 *
 * 本文件只转出 core，**刻意不 `export *` 全部领域**：`@/lib/queries` 被大量
 * 路由共享，若在这里汇总所有领域，rolldown 会把只属于单个懒加载页面的写层
 * 一并塞进首屏 chunk（实测主包 +13 kB / gzip +3.2 kB）。领域模块按需直引
 * `@/lib/queries/<domain>`，既保留统一入口，也不牺牲分包预算。
 */
export * from './core'
