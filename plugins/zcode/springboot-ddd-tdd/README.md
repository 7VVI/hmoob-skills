# springboot-ddd-tdd

ZCode 插件：Spring Boot 业务后端的统一写法，共 1 个技能 `springboot-ddd-tdd`。把 DDD 领域模型分层、编码规范和 TDD（先写失败测试）落成一套可执行的日常开发流程，让不同的人、不同的会话写出来的代码在分层、命名、异常、日志、测试形态上保持一致。

适用于 Spring Boot 2.x / 3.x + MyBatis-Plus 技术栈的业务服务。JPA 项目同样适用，把仓储部分换成 `Repository` 即可。

| 技能 | 用途 |
|---|---|
| `springboot-ddd-tdd` | 从摸底、建模、列用例到 RED → GREEN → REFACTOR 的完整工作流；“一段逻辑该放哪一层”决策表；编码规范默认值；完成前自检 |

## 核心思想

1. **规则离数据越近越好，离 Spring 越远越好。** 业务规则写成实体、值对象的方法，能用 `new` 出来直接测。
2. **Service 只做编排。** 应用服务的方法体是“加载 → 领域行为 → 落库 → 发消息”。
3. **先摸底，再动手。** 沿用项目已有的基础设施；项目没有约定的，才用技能给出的默认写法。
4. **没有先失败的测试，就不写生产代码。**
5. **外部系统经端口访问。** 第三方系统、消息、文件存储走“接口 + 适配器”，外部 DTO 不泄进领域层。

前四条中的思想和第 5 条不让步；编码规范类内容（命名后缀、注入方式、工具类、响应包装）以项目既有为准，同一仓库内的一致性优先于默认值。

## 参考资料

技能带有三份参考文件，技能正文会说明什么时机读哪一份：

| 文件 | 什么时候读 |
|---|---|
| `skills/springboot-ddd-tdd/references/domain-modeling.md` | 设计新规则、决定逻辑放哪、给存量 Service 瘦身：聚合、实体行为方法、值对象、三类 Service、端口与适配器 |
| `skills/springboot-ddd-tdd/references/tdd.md` | 写任何测试之前：红绿重构、诚实测试、反模式、借口清单（JUnit 5 + Mockito + Maven / Gradle） |
| `skills/springboot-ddd-tdd/references/layer-patterns.md` | 写外围代码时：Controller、入参 / 出参、表服务、Mapper XML、事务、锁、定时任务、消息、第三方对接 |

## 在 ZCode 中使用

1. 通过插件市场安装 `springboot-ddd-tdd`，或在 **设置 → 插件** 中启用它。
2. 直接描述需求，ZCode 会按技能描述匹配，例如“给优惠券加一个按周的类型，外部新增接口也要能传”“这个字段为空时会空指针，修一下”。也可以用 `/springboot-ddd-tdd` 显式调用。
3. 技能目录内有它自己的 `references/`，正文中的 `references/...` 相对于技能目录解析，按需读取即可。

## 范围与限制

- 技能给出的是写法与流程，不绑定具体业务项目。示例使用中性的“优惠券核销”领域，不含任何项目专有的类名或配置。
- 示例里的统一响应、业务异常、分页包装等类名都是占位，使用时换成项目里对应的那一个。
- 核心示例（实体行为方法、值对象、枚举、应用服务、Controller、测试写法）的逻辑在 Spring Boot 2.6 + MyBatis-Plus 3.5 + JUnit 5 的测试工程里编译并运行通过；Mapper XML、编程式锁、导出等片段只做了静态核对。
- 技能要求先写失败测试再写实现。需要真实中间件的集成测试能否运行取决于本机环境，技能要求在汇报里逐个说明没跑的测试。
- 内容与 [DeepSeek Harness 版](../../deepseek/springboot-ddd-tdd/README.md) 同源，差异只在插件清单和入口。

## 安装

见 [ZCode 插件说明](../README.md)。市场条目登记在仓库根目录的 [marketplace.json](../../../marketplace.json)。
