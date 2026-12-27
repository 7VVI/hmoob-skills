---
name: springboot-ddd-tdd
description: Spring Boot 业务后端的统一写法（MyBatis-Plus 技术栈）——DDD 领域模型分层、编码规范、TDD 先写失败测试。新增或修改接口、Service、实体业务规则、枚举、Mapper/XML、定时任务、消息、第三方对接，编写或修改单元测试，修复业务 bug，重构业务逻辑，或评审"这段逻辑该放哪一层"时使用。只要任务涉及 Spring Boot 的 Java 业务代码就先加载，即使用户没有提到 DDD 或 TDD。
---

# Spring Boot 业务开发模式（DDD + TDD）

Spring Boot 业务后端的领域建模、分层写法、编码规范和测试驱动流程。目的只有一个：不同的人、不同的会话、不同的项目，照着写出来的代码在分层、命名、异常、日志、测试形态上完全一致。

适用 Spring Boot 2.x / 3.x + MyBatis-Plus + Maven 的业务服务。JPA 项目同样适用，把仓储部分换成 `Repository` 即可。

## 核心思想

1. **规则离数据越近越好，离 Spring 越远越好。** 业务规则写成实体、值对象的方法，能用 `new` 出来直接测。
2. **Service 只做编排。** 应用服务的方法体是"加载 → 领域行为 → 落库 → 发消息"的步骤目录，不写比较业务字段的 `if`。
3. **先摸底，再动手。** 先找项目里已有的同类实现和基础设施并沿用；项目没有约定的，才用本 skill 的默认写法。
4. **没有先失败的测试，就不写生产代码。**
5. **外部世界经端口访问。** 第三方系统、消息、文件存储都走"接口 + 适配器"，不让外部 DTO 泄进领域层。

第 1、2、4、5 条是思想，不让步。**编码规范**（命名后缀、注入方式、工具类、响应包装）以项目既有为准——同一个仓库里的一致性优先于任何默认值。下文出现 `RestResult`、`ResponseHelper`、`BusinessException`、`ErrorCode`、`PageResult` 这类名字，都是"项目里对应的那个"，摸底时找出来。

## 何时激活

- 新增接口、用例、业务规则、枚举、定时任务、消息、第三方对接
- 修改既有业务逻辑、修 bug、重构 Service
- 编写或修改单元测试
- 评审代码，判断"这段逻辑该放哪一层"

构建、提交、配置密钥等项目规范仍以项目自己的说明文件为准。

## 工作流

按顺序执行，第 4 步不能跳。

1. **摸底**，两件事：
   - 找同一聚合的既有实现（Controller → Service → Mapper → 入参/出参对象），挑最近、最完整的一处当模板。
   - 找项目的基础设施，全程沿用：统一响应及封装方法、业务异常与错误码、全局异常处理、登录校验注解、当前用户上下文、分布式锁 / 限流注解、分页包装、租户过滤、定时任务框架、消息通道。grep `RestControllerAdvice`、`ExceptionHandler`、`RuntimeException` 的子类、任一 `@RestController` 的返回类型，几分钟就能摸清。
2. **建模**：把需求写成一条条"主语 + 动词 + 条件 + 结果"的规则，主语就是聚合根。再按下面的决策表决定每条规则落在哪一层。要加新规则或拿不准时读 `references/domain-modeling.md`。
3. **列用例**：每条规则写成一行"输入 → 期望"，包含正常路径、每种违例、边界值。这些行就是测试方法。
4. **RED → GREEN → REFACTOR**：先让测试失败，再写最少实现，见下文"测试驱动"。写测试前读 `references/tdd.md`。
5. **接线**：按所在层补齐外围代码（Controller、入参/出参对象、Mapper XML、定时任务、适配器），读 `references/layer-patterns.md`。
6. **收尾**：跑模块单测回归 → 过一遍"完成前自检" → 按项目的提交规范写提交信息。

## 目录结构（默认）

项目已有目录结构的，映射到对应位置，不为了套这个布局去搬代码。

```
<包根>
├── controller/          HTTP 入口
├── service/             接口；impl/ 放实现
│   └── <领域>/          该领域的应用服务 XxxBizService（+ impl/）和领域服务 XxxCalculator
├── mapper/              MyBatis-Plus Mapper 接口；XML 放 resources 下同名目录
├── model/               实体 = 聚合根
├── domain/
│   ├── vo/<领域>/       入参对象
│   ├── dto/<领域>/      出参对象
│   ├── dao/             读模型（多表联查的扁平投影）
│   ├── bo/<领域>/       值对象、领域计算结果
│   └── enums/           枚举
├── config/ annotation/ aop/ convert/ validator/    横切
└── mq/ job/ handler/ gateway/                      基础设施：消息、定时任务、外部适配器
```

| 类型 | DDD 角色 | 放什么 | 默认命名 |
|---|---|---|---|
| Controller | 门面 | 绑定参数、声明注解、调一个 service 方法 | `XxxController` |
| 入参对象 | 命令 | 请求体 + 校验注解 | `XxxAddVo` `XxxBindVo` |
| 出参对象 | 查询结果 | 响应、分页行、详情 | `XxxDto` `XxxPageDto` `XxxDetailDto` |
| 读模型 | — | 多表联查的扁平投影，只读 | `XxxDao` |
| 实体 | 聚合根 | MyBatis-Plus 实体 + 业务行为方法 | 表对应的名词，如 `Coupon` |
| 值对象 | 值对象 | 不可变的中间结果、条件、区间 | `XxxResult` `XxxPeriod` |
| 枚举 | 值对象 | `code + desc` | `XxxEnum` |
| 表服务 | 仓储门面 | 单表存取与查询（`extends IService<Model>`） | `XxxService` |
| 应用服务 | 应用服务 | 用例编排：加载 → 领域行为 → 落库 → 发消息 | `XxxBizService` |
| 领域服务 | 领域服务 | 纯计算、策略，不碰数据库 | `IXxxCalculator` `XxxRule` |
| 端口 / 适配器 | 防腐层 | 对外部系统的抽象及其实现 | `XxxGateway` `IXxxProducer` |

后缀只是一种叫法。项目里入参叫 `Dto`、出参叫 `Vo` 的，跟随项目，但从今天起不要混用。

## 一段逻辑该放哪一层

| 这段逻辑… | 放到 | 例 |
|---|---|---|
| 只看一个实体自己的状态就能判断 | 实体的行为方法（`model/`） | "已使用的优惠券不能再次核销" |
| 纯计算，不碰数据库和 Spring | 值对象（`domain/bo/`）或领域服务 | 有效期判断 `ValidityPeriod.contains(now)` |
| 要查库、跨多个实体、要开事务 / 加锁 / 调外部 | 应用服务 `XxxBizServiceImpl`，方法体只有"加载 → 领域行为 → 落库 → 发消息" | `CouponBizServiceImpl.redeem` |
| 单表的查询与存取 | 表服务 `XxxServiceImpl` 或 Mapper XML | `getByCode` |
| 格式校验（非空、长度、邮箱） | 入参对象上的校验注解 | `@NotNull(message = "优惠券ID不能为空")` |

口诀：规则离数据越近越好，离 Spring 越远越好。

## 依赖方向

```
controller ──▶ service 接口 ──▶ model + domain/bo + domain/enums   （领域层）
                    │
                    └─▶ mapper、外部系统   （只在这一层出现）
```

- 领域层 = `model/`、`domain/bo/`、`domain/enums/`，三者可以互相引用，也可以引用领域服务（`*Calculator`、`*Rule`）。里面不出现 Spring 容器、MyBatis-Plus 的 `LambdaQueryWrapper`、Servlet、JSON 工具、表服务（`*Service`）和 Mapper，出现就是放错了层。这条保证它们能用 `new` 出来直接测。
- `controller/` 只依赖 service 接口和入参 / 出参 / 读模型，不出现 `mapper`、`model`、业务 `if`。
- `mapper/` 只被同名的 `XxxServiceImpl` 使用。

## Controller

```java
@Tag(name = "优惠券")
@RestController
@RequestMapping("/coupon")
public class CouponController {

    @Resource
    private CouponBizService couponBizService;

    @Operation(summary = "核销优惠券", description = "用户在订单中使用一张优惠券")
    @PostMapping(value = "/redeem")
    public ResponseEntity<RestResult<Boolean>> redeem(@Valid @RequestBody CouponRedeemVo vo) {
        return ResponseHelper.success(couponBizService.redeem(vo));
    }
}
```

按调用方叠加项目已有的横切注解：

| 需要 | 加什么 |
|---|---|
| 需要登录 | 登录校验注解放**类上**，一次管全部接口；豁免的方法单独标 |
| 留操作日志 | 操作日志注解 |
| 并发冲突敏感 | 分布式锁注解，key 取业务唯一键（订单号、流水号） |
| 限流 | 限流注解，key 用 `业务:动作` |

## 领域行为写在聚合根上

规则不写成 service 里的 `if`，写成实体的方法。`now` 由调用方传入，测试才有确定的时间。

```java
// model/Coupon.java —— 字段与注解不变，业务方法放在字段之后
/**
 * 核销优惠券，规则不满足时抛出业务异常
 *
 * @param userId 核销人
 * @param now    核销时间
 * @return true 表示本次完成核销；false 表示此前已被该用户核销（重复提交）
 */
public boolean redeemBy(Integer userId, Date now) {
    // 1. 有效期
    if (!validityPeriod().contains(now)) {
        throw new BusinessException(ErrorCode.BUSINESS_ERROR, "优惠券不在有效期内");
    }
    // 2. 幂等：本人重复提交直接返回，已被他人使用则拒绝
    if (CouponStatusEnum.USED.getCode().equals(status)) {
        if (userId.equals(usedBy)) {
            return false;
        }
        throw new BusinessException(ErrorCode.BUSINESS_ERROR, "优惠券已被使用");
    }
    // 3. 状态：只有未使用的券才能核销
    if (!CouponStatusEnum.UNUSED.getCode().equals(status)) {
        throw new BusinessException(ErrorCode.BUSINESS_ERROR, "优惠券已作废");
    }
    // 4. 变更状态
    this.status = CouponStatusEnum.USED.getCode();
    this.usedBy = userId;
    this.usedTime = now;
    return true;
}

/**
 * 有效期
 */
private ValidityPeriod validityPeriod() {
    return ValidityPeriod.builder().start(validFrom).end(validTo).build();
}
```

应用服务里只剩编排。需要另一个聚合数据的规则（跨聚合）留在这里：

```java
// service/coupon/impl/CouponBizServiceImpl.java
@Override
public Boolean redeem(CouponRedeemVo vo) {
    // 1. 加载聚合
    Coupon coupon = couponService.getById(vo.getCouponId());
    if (ObjectUtil.isNull(coupon)) {
        throw new BusinessException(ErrorCode.DATA_NOT_EXIST, "优惠券不存在");
    }
    // 2. 跨聚合规则：同时看订单和券，留在应用层
    Order order = orderService.getById(vo.getOrderId());
    if (order.getAmount().compareTo(coupon.getThresholdAmount()) < 0) {
        throw new BusinessException(ErrorCode.BUSINESS_ERROR, "订单金额未达到优惠券使用门槛");
    }
    // 3. 领域行为：券自身的规则在实体上，不满足会抛业务异常
    boolean redeemed = coupon.redeemBy(vo.getUserId(), new Date());
    if (!redeemed) {
        return true;
    }
    // 4. 落库
    transactionTemplate.executeWithoutResult(status -> {
        couponService.updateById(coupon);
        orderService.applyDiscount(order.getId(), coupon.getDiscountAmount());
    });
    return true;
}
```

业务字段的状态变更走行为方法，不在 service 里散落 `setStatus(...)`。完整做法和存量代码的迁移见 `references/domain-modeling.md`。

## 测试驱动

```
没有先失败的测试，就不写生产代码
```

新功能、修 bug、改行为、重构都走 RED → GREEN → REFACTOR：

| 步骤 | 做什么 | 判定 |
|---|---|---|
| 1. 写测试 | 引用还不存在的方法，一个测试只验一条规则 | — |
| 2. 跑 | 拿到 `COMPILATION ERROR`——被测方法还不存在 | **编译错误不算 RED** |
| 3. 打桩 | 只补方法签名，返回 `null / false / 0`，`void` 留空 | — |
| 4. 确认 RED | 测试**失败**，且原因正是"功能未实现" | `Failures: 1`，读一遍失败信息 |
| 5. GREEN | 写刚好让它通过的最少代码 | `Tests run: N, Failures: 0, Errors: 0` |
| 6. REFACTOR | 去重、改名、抽方法，保持绿灯 | 再跑一次 |

Java 是静态语言，测试先于被测方法存在，所以第一次一定是编译失败。打桩这一步是为了把"编译错误"变成"断言失败"——只有亲眼看到断言失败，才知道测试测的是对的东西。桩里不写任何业务逻辑。

```bash
# 单模块项目：只跑一个测试类
mvn -Dtest=CouponTests test

# 多模块项目：带 -am 让上游模块从源码一起编译，否则会用本地仓库里过期的兄弟模块 jar
mvn -pl <模块目录> -am -Dtest=CouponTests -Dsurefire.failIfNoSpecifiedTests=false test

# Gradle 项目
./gradlew test --tests 'com.example.coupon.CouponTests'

# 看结果：直接读 surefire 报告。控制台日志可能是混合编码，grep 会把它当二进制
cat <模块目录>/target/surefire-reports/<包路径>.CouponTests.txt
```

- 用项目能跑的那个 Maven（`mvn` 或项目的 wrapper）。
- `-Dsurefire.failIfNoSpecifiedTests=false` 配合 `-am` 必须加，否则没有这个测试的上游模块会直接失败。
- `BUILD SUCCESS` 不等于测试跑了：`-Dtest` 拼错时一个测试都没跑，照样 SUCCESS。以报告里的 `Tests run` 为准。

测试写在哪一层：

| 被测对象 | 类型 | 怎么构造 |
|---|---|---|
| `model` 业务方法、`domain/bo`、`domain/enums`、领域服务 | 纯单元测试 | `new`，无 Spring、无 Mockito |
| `*BizServiceImpl`、定时任务 | 单元测试 + Mockito | `new Impl()` + `ReflectionTestUtils.setField` 注入 mock |
| Mapper XML、事务传播、租户过滤 | 集成测试（`@SpringBootTest`） | 真实中间件，`try/finally` 清理数据 |
| Controller | 不写单元测试 | 只做转发 |

测试写法、反模式和借口清单见 `references/tdd.md`。

## 编码规范（默认值）

项目里已有同类约定的，跟随项目。没有的，按这张表。

| 约定 | 写法 |
|---|---|
| 依赖注入 | 全项目统一一种。默认 `@Resource` 字段注入（Boot 3 是 `jakarta.annotation.Resource`） |
| 实体 | `@Data @NoArgsConstructor @AllArgsConstructor @Builder`；字段逐个标 `@TableField("列名")`，主键 `@TableId` |
| 判空 / 字符串 / 集合 | 全项目统一一套工具类（hutool 或 commons-lang3），不混用 |
| 枚举比较 | `枚举.getCode().equals(字段)`，枚举在前，字段为 null 不会 NPE |
| 业务异常 | `throw new BusinessException(ErrorCode.XXX, "提示文案")`，由全局异常处理转成统一响应；不抛裸 `RuntimeException` |
| 文案 | 界面语言的中文字面量。领域层不调用需要 Spring 上下文的 i18n 工具，否则单元测试跑不起来 |
| 日志 | 类上 `@Slf4j`；`{}` 占位；异常堆栈作为最后一个参数传给 `log.error("xxx失败，id：{}", id, e)`；日志带上业务键 |
| 事务 | 编排用 `TransactionTemplate`（注入 bean）；单方法用 `@Transactional(rollbackFor = Exception.class)`；必须独立提交用 `REQUIRES_NEW` |
| 外部调用 | 放在数据库事务之外；必须一致时用本地事务消息（Outbox） |
| 金额 | `BigDecimal`，`RoundingMode.HALF_UP`，明确小数位 |
| 时间 | 领域方法的 `now` 由调用方传入，不在领域代码里 `new Date()` |
| 接口文档 | 类上 `@Tag`，方法上 `@Operation`，参数 `@Parameter`，出入参字段 `@Schema(description)` |
| 注释 | 文件头写作者和日期；接口方法、public 方法写 Javadoc；方法体用 `// 1.` `// 2.` 标步骤；注释解释"为什么" |
| 方法体 | 不超过 30 行、嵌套不超过 2 层、参数不超过 5 个；卫语句提前返回 |
| 禁止 | `System.out`、`printStackTrace()`、`catch` 后吞异常、魔法值、测试专用方法进生产类 |

## 完成前自检

- [ ] 新增的业务规则都在实体 / 值对象 / 领域服务上，service 里只剩编排
- [ ] 每条规则都有先失败后通过的测试；违例分支和边界各有用例
- [ ] 实体业务字段的变更都走行为方法，没有散落的 `setStatus(...)`
- [ ] 入参 / 出参字段有文档注解，校验有 `message`，格式类规则才放进参对象
- [ ] 新测试全绿；模块里原有的纯单元测试仍然全绿
- [ ] 需要的集成测试已写；跑不了的（缺中间件）在汇报里逐个点名
- [ ] 沿用了项目既有的基础设施，没有另起一套响应包装、异常类型或工具类
- [ ] 没有写死密钥
- [ ] 汇报写明：跑了哪些命令、结果如何、哪些没跑及原因

## 常见走样

遇到下面这些存量写法不要照抄；改到它时先补特征测试，再把规则搬进聚合根。

- 规则写成 service 里比较实体 getter 的内联 `if`——贫血模型，只有起了 Spring 环境才能验证。
- Controller 里算业务值（`vo.getType().getDuration()`），或直接调 Mapper。
- 同一个仓库里混用 `@Resource`、`@Autowired`、构造器注入，或混用多种判空写法。
- 带本机绝对路径和 `System.out` 的"联调草稿"测试。
- 在事务回调里发消息 / 调 HTTP，失败即回滚。

## 参考资料

| 文件 | 什么时候读 |
|---|---|
| `references/domain-modeling.md` | 设计新规则、决定逻辑放哪、给存量 service 瘦身 |
| `references/tdd.md` | 写任何测试之前 |
| `references/layer-patterns.md` | 写 Controller / 入参出参 / 表服务 / Mapper XML / 事务 / 锁 / 定时任务 / 消息 / 第三方对接 |

**记住**：规则离数据越近越好，离 Spring 越远越好；没看到测试失败，就不算做过。
