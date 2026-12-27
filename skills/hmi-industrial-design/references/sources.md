# 设计来源与取舍

本 skill 以用户对原生 HMI 对照实验的审阅和实际界面问题为主，独立归纳可复用原则，不规定具体案例的页面或色板。

- [timhok/hmi-design](https://github.com/timhok/hmi-design/tree/28829666d5ce09c6bc73ea2b4da1406569cd7ed8/hmi-design-full)：吸收任务组织、统一视觉语法、失效可见和情境感知。不照搬固定四层页面、所有关键操作一律多次确认、固定刷新时间等与既有产品条件可能冲突的规则。
- [icebear-guo/HMI-UI-Design-Skill](https://github.com/icebear-guo/HMI-UI-Design-Skill/tree/c0f15ffb936342e335784a160d3d0005cbd16095/hmi-ui-design)：吸收组件独立、设备关系、分区与配色一致性。实际交付平台由用户任务决定，不附带模板品牌，不强制 HTML 或素材切片流程。
- 原生实验中的发现：相同数量的数值控件可以因边框、底色和字重产生明显不同的视觉密度；统一样式仍需信息优先级；启动回执长期保留会与当前暂停状态冲突。故将只读数值、输入和动作分为不同视觉语法，并明确当前状态与历史回执的归属。

这些是设计方法与本地实验观察，不是 ISA-101 符合性认证或实体面板人因结论。
