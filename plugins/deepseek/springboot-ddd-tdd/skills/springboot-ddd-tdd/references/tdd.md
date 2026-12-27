# 测试驱动开发（TDD）

写测试、改测试、加 mock 之前读这一篇。

策略来自 [obra/superpowers · test-driven-development](https://github.com/obra/superpowers/tree/main/skills/test-driven-development)，按 Java + Spring Boot + JUnit 5 + Mockito + Maven 落地。

## 概述

先写测试。看它失败。再写最少的代码让它通过。

**核心原则：没亲眼看到测试失败，就不知道它测的是不是对的东西。**

**违反规则的字面，就是违反规则的精神。**

### 何时使用

总是：新功能、修 bug、重构、改行为。

例外（需要用户同意）：一次性原型、生成代码、纯配置文件、没有任何分支的纯转发代码（Controller 方法、Lombok 生成物）。

冒出"这次先不写测试"的念头？停。那是在给自己找借口。

### 铁律

```
没有先失败的测试，就不写生产代码
```

已经先写了实现？删掉，重来。不保留当"参考"，不"改一改"接着用，不看着它写测试——删就是删。从测试出发重新实现。

## 红 → 绿 → 重构

```
写失败测试 ──▶ 确认失败原因正确 ──┬─ 否 ─▶ 修测试，重跑
                                  └─ 是 ─▶ 写最少实现 ──▶ 确认全部通过 ──▶ 重构（保持绿灯）──▶ 下一条规则的失败测试
```

### 1. RED：写一个失败的测试

最小的、能说明"应该发生什么"的测试：

```java
// ✅ 好：名字说清行为，测真实对象，一次一条规则
@Test
void redeemByShouldRejectWhenAlreadyRedeemedByAnotherUser() {
    Coupon coupon = unusedCoupon();
    coupon.redeemBy(1, new Date(1_500L));

    BusinessException ex = assertThrows(BusinessException.class, () -> coupon.redeemBy(2, new Date(1_600L)));

    assertEquals(ErrorCode.BUSINESS_ERROR, ex.getErrorCode(), "已被他人使用的优惠券不能再次核销");
}
```

```java
// ✗ 差：名字含糊，测的是 mock
@Test
void testRedeem() {
    CouponService couponService = mock(CouponService.class);
    when(couponService.getById(any())).thenReturn(coupon);
    assertNotNull(couponService.getById(1));
}
```

要求：一条规则一个测试；名字描述行为；测真实代码，mock 只用在边界。

### 2. 确认 RED（必须做，不能跳）

Java 里分两步：

1. 先跑一次，拿到 `COMPILATION ERROR`——被测方法还不存在。**编译错误不是有效的 RED。**
2. 打桩：只写方法签名，返回 `null` / `false` / `0`，`void` 方法留空。再跑。

确认：

- 测试**失败**（`Failures: N`），不是 Error、不是编译失败
- 失败信息和你预期的规则一致
- 失败是因为功能没实现，不是笔误、空指针、拼错方法名

测试直接通过？说明在测已有行为，改测试。报 Error（多半是桩返回 `null` 引起的 NPE）？在断言前加一行 `assertNotNull(result, "…")`，让失败原因可读。

### 3. GREEN：最少的实现

写刚好能让测试通过的代码。不顺手加功能、不重构别的代码、不"顺便优化"——测试没要求的参数、重试、缓存都不要加。

### 4. 确认 GREEN（必须做）

- 这个测试通过
- 其它测试仍然通过
- 输出干净：没有新冒出来的 ERROR / 堆栈

测试失败？改实现，不改测试。别的测试挂了？现在就修。

"别的测试"指整个模块，不只是你刚写的那个文件。

### 5. REFACTOR

绿灯之后才做：去重、改名、抽方法。保持绿灯，不加行为。

## 命令

```bash
# Maven 单模块：单个测试类 / 多个类 / 单个方法
mvn -Dtest=CouponTests test
mvn -Dtest='CouponTests,OrderBizServiceImplTests' test
mvn -Dtest='CouponTests#redeemByShould*' test

# Maven 多模块：带 -am，上游模块从源码一起编译
mvn -pl <模块目录> -am -Dtest=CouponTests -Dsurefire.failIfNoSpecifiedTests=false test

# Maven：模块全部测试（含需要真实环境的集成测试）
mvn -pl <模块目录> -am test

# Gradle
./gradlew test --tests 'com.example.coupon.CouponTests'
```

读结果：

```bash
cat <模块目录>/target/surefire-reports/<包路径>.CouponTests.txt
# Tests run: 6, Failures: 1, Errors: 0, Skipped: 0, Time elapsed: 1.2 s  ← 形如这样
```

坑：

- 用项目能跑的那个 Maven（`mvn` 或项目的 wrapper）。
- 多模块一定要 `-am`。不带的话 Maven 用本地仓库里过期的兄弟模块 jar，报"找不到符号"。
- `-Dsurefire.failIfNoSpecifiedTests=false` 必须加：`-am` 会带上没有这个测试的上游模块，不加会直接失败。
- 控制台日志可能是 GBK/UTF-8 混排，`grep` 会当成二进制不输出；要 grep 就加 `-a`。
- `BUILD SUCCESS` 只说明 Maven 没报错。`-Dtest` 拼错时实际一个测试都没跑，照样 SUCCESS。以 surefire 报告里的 `Tests run` 为准。
- 测试类名要落在框架的默认发现规则里（Maven 默认 `Test*`、`*Test`、`*Tests`、`*TestCase`），否则会被静默跳过。

## 测什么、怎么构造

| 被测对象 | 类型 | 构造方式 | 测什么 |
|---|---|---|---|
| `model` 业务方法、`domain/bo`、`domain/enums`、领域服务、工具类静态方法 | 纯单元测试 | `new` / 静态调用；无 Spring、无 Mockito | 所有规则：正常、每条违例、边界（0、null、空集合、临界时间） |
| `*BizServiceImpl` | 单元测试 + Mockito | `new XxxBizServiceImpl()` + `ReflectionTestUtils.setField` | 编排：加载了什么、领域行为之后落了什么、失败时的补偿、对外部端口调没调、调用顺序 |
| 定时任务 | 单元测试 + Mockito | 同上；任务上下文用 mock | 单条记录失败不阻断其它记录、空列表直接返回 |
| 类型转换器 | 纯单元测试 | `new XxxConverter().convert("1")` | 合法值、非法值、null |
| 表服务里只拼 `LambdaQueryWrapper` 的查询 | 不写单元测试 | — | 那是在测 MyBatis-Plus；SQL 正确性交给集成测试 |
| Mapper XML、事务传播、租户过滤 | 集成测试（`@SpringBootTest`） | 真实中间件；数据 `try/finally` 清理 | SQL 结果、`REQUIRES_NEW` 是否独立提交 |
| Controller | 不写单元测试 | — | 只做转发；接口行为联调 / Swagger 验证 |

写集成测试前先确认本机连得上项目依赖的中间件。连不上就只写不跑，并在汇报里逐个列出没跑的测试。

## 测试的形态

- 类名 `XxxTests`（跟随项目习惯），与被测类同包，放 `src/test/java`。类和方法不加 `public`。
- 方法名 = 行为：`被测方法 + Should + 预期`，需要时加 `When + 条件`。例：`redeemByShouldBeIdempotentWhenAlreadyRedeemedBySameUser`。
- 方法体三段，空行分隔：准备 → 执行 → 断言。
- 断言带一句说明业务规则的话：`assertTrue(redeemed, "有效期内未使用的券应核销成功")`。
- 一组同形的规则用参数化：`@ParameterizedTest` + `@ValueSource` / `@EnumSource` / `@CsvSource`。
- 准备数据的辅助方法用 `private static`，命名说清状态：`unusedCoupon()`、`paidOrder()`。

### 领域对象：`new` 出来直接测

```java
class CouponTests {

    private static Coupon unusedCoupon() {
        return Coupon.builder()
                .status(CouponStatusEnum.UNUSED.getCode())
                .validFrom(new Date(1_000L))
                .validTo(new Date(2_000L))
                .build();
    }

    @Test
    void redeemByShouldMarkUsedAndRecordUserAndTime() {
        Coupon coupon = unusedCoupon();
        Date now = new Date(1_500L);

        boolean redeemed = coupon.redeemBy(7, now);

        assertTrue(redeemed, "有效期内未使用的券应核销成功");
        assertEquals(CouponStatusEnum.USED.getCode(), coupon.getStatus());
        assertEquals(7, coupon.getUsedBy());
        assertEquals(now, coupon.getUsedTime(), "核销时间应使用调用方传入的时间");
    }

    @ParameterizedTest
    @ValueSource(longs = {999L, 2000L})
    void redeemByShouldRejectWhenNotInValidity(long time) {
        Coupon coupon = unusedCoupon();

        BusinessException ex = assertThrows(BusinessException.class, () -> coupon.redeemBy(7, new Date(time)));

        assertEquals(ErrorCode.BUSINESS_ERROR, ex.getErrorCode(), "有效期含开始时刻、不含结束时刻");
    }
}
```

### 应用服务：mock 边界，反射注入

生产代码用字段注入，测试里用反射赋值。不要为了测试去改生产代码的注入方式。

```java
class CouponBizServiceImplTests {

    private CouponBizServiceImpl couponBizService;
    private CouponService couponService;
    private OrderService orderService;

    @BeforeEach
    void setUp() {
        couponBizService = new CouponBizServiceImpl();
        couponService = mock(CouponService.class);
        orderService = mock(OrderService.class);
        ReflectionTestUtils.setField(couponBizService, "couponService", couponService);
        ReflectionTestUtils.setField(couponBizService, "orderService", orderService);
        ReflectionTestUtils.setField(couponBizService, "transactionTemplate",
                new TransactionTemplate(mockTransactionManager()));
    }

    private static PlatformTransactionManager mockTransactionManager() {
        PlatformTransactionManager txManager = mock(PlatformTransactionManager.class);
        when(txManager.getTransaction(any())).thenReturn(mock(TransactionStatus.class));
        return txManager;
    }

    @Test
    void redeemShouldRejectWhenCouponNotExists() {
        when(couponService.getById(1)).thenReturn(null);

        BusinessException ex = assertThrows(BusinessException.class,
                () -> couponBizService.redeem(new CouponRedeemVo()));

        assertEquals(ErrorCode.DATA_NOT_EXIST, ex.getErrorCode(), "券不存在时不能核销");
        verifyNoInteractions(orderService);
    }
}
```

- 边界 = 仓储门面（`XxxService`）、端口（`*Gateway`、`IXxxProducer`）、`TransactionTemplate`、任务上下文。领域对象（实体、值对象、枚举）绝不 mock。
- `new` 出来的对象没有代理，方法上的 `@Transactional` / 分布式锁 / 限流注解在单元测试里不生效——这正是想要的：这些是集成行为，交给集成测试。
- 被测方法读当前用户时，测试里把用户放进项目的上下文工具，`@AfterEach` 里清掉，避免串到别的测试。

## 写诚实的测试

两个原则：

```
1. 每个测试说得清它抓住的是哪种坏法
2. 每个测试都在跑真实的东西
```

### 说出它抓什么

写测试体之前先回答：**生产代码怎么改会让这个测试失败——那种改法是 bug 还是决策？** 测试靠抓"走错分支、漏了副作用、传错参数、边界、契约被破坏"才有价值。

**期望值独立推导。** 用字面量和手工核对过的数据。用被测代码（或它的辅助方法）算出来的期望值，怎么改都通过：

```java
// ✗ 镜像断言：期望值用被测代码的逻辑重算一遍，实现错了它也跟着错
assertEquals(new BigDecimal("19.90").multiply(new BigDecimal("0.13")), invoice.getTax());

// ✓ 手算的字面量：19.90 × 13% = 2.587，保留两位四舍五入 = 2.59
assertEquals(new BigDecimal("2.59"), invoice.getTax());
```

**不写变更探测器。** 只有"有意为之的改动"才会让它失败的测试——常量值、报错文案的逐字匹配、私有结构——重构时误报，出 bug 时睡大觉。测依赖这个决定的行为：不是断言 `MAX_RETRY == 5`，而是"失败重试 5 次，第 6 次不发生"；不是逐字断言文案，而是断言 `ErrorCode`。

**测自己的代码，不测框架。** 只测自己的代码在边界上的契约。构造器、getter、常量、纯转发的代码不写测试——除非它们做了校验、默认值、换算。

### 跑真实的东西

**mock 不承载断言。** 对着 mock 断言，mock 在就过、mock 不在就挂，说明不了组件本身。你要检查的是 mock，就去掉 mock 或删掉断言。

用户会这么问你："我们是在测 mock 的行为吗？"

**在正确的层级 mock。** 先弄清真实方法的副作用，再决定替换哪一层：mock 慢的、外部的操作（数据库、HTTP、Redis），保留测试依赖的部分。"保险起见 mock 一下"会把被测逻辑依赖的副作用一起吞掉。

**替身要具体。** 参数、次数、顺序是契约的一部分时就断言出来——`any()` 万能匹配等于什么都没验。成功、失败、异常各给一份桩数据，让走错分支的代码满足不了期望。

```java
// ✗ 什么都能匹配
verify(invoiceGateway).cancelInvoice(any());

// ✓ 契约里的具体参数
verify(invoiceGateway, never()).cancelInvoice("INV20260101001");
```

**桩数据照真实的完整结构造。** 真实返回有几个字段就造几个，不只是你读到的那几个——下游哪天多读一个字段，残缺的桩会让测试静默通过、集成环境才炸。

**生产类里只有生产方法。** 只有测试在用的清理 / 辅助方法放进测试代码，不要加到生产类上。问自己：这个方法是不是只有测试调？这个类是否拥有这份资源的生命周期？

**mock 比测试逻辑还长时，换集成测试。** 用户会问："这里真的需要 mock 吗？"

### 变异检查

收尾前在脑子里改坏生产代码，每种真实可能的改坏至少要有一个测试失败：

- 常量或参数写错
- 走错分支
- 漏了状态变更或副作用
- 返回空值或默认值
- 漏了对 0、空、null、越权、非法输入的校验

没人抓的变异 = 这块行为没有保护，或者这个测试是同义反复。

### 门禁

写测试体之前：

```
说出会让这个测试失败的生产代码改动
  说不出                 → 改成可观察的行为再测
  只能是"文案/常量改了"   → 变更探测器，改测依赖它的行为
确认期望值不是被测代码算出来的
  用到了                 → 换成字面量或手工核对的数据
```

加 mock 或测试辅助方法之前：

```
列出真实方法的副作用，测试依赖的保留为真，只 mock 它下面那层的慢/外部操作
桩的返回值照真实结构的完整字段造
只在测试里用的方法，放进测试代码，不进生产类
准备对 mock 断言？→ 去掉 mock 或删掉断言
```

## 反模式

```
1. 永远不测 mock 的行为
2. 永远不在生产类里加只有测试用的方法
3. 永远不在不了解依赖的情况下 mock
```

| 反模式 | 症状 | 修正 |
|---|---|---|
| 测 mock 的行为 | 断言的是 mock 的存在 / 返回 | 测真实组件，或不 mock |
| 生产类里的测试专用方法 | 某个 public 方法只有测试调 | 挪到测试代码 |
| 不了解就 mock | "保险起见 mock 一下"，把被测逻辑依赖的副作用也吞了 | 先看真实方法有什么副作用，只 mock 慢 / 外部那层 |
| 残缺的桩 | 只造了当前读到的字段 | 照真实返回结构完整地造 |
| 测试是事后补的 | "实现完了，没写测试，可以测了" | 没有先失败的测试就不算完成 |
| mock 过于复杂 | setup 超过测试的一半 | 考虑集成测试 |

## 常见借口

| 借口 | 现实 |
|---|---|
| "太简单不用测" | 简单代码也会坏，测一下很快 |
| "写完再测" | 事后写的测试一跑就过，什么也证明不了——你只验证了自己记得的场景 |
| "手动测过了" | 手测没有记录、不能重跑、压力下必漏 |
| "起 Spring 太重了" | 这正是把规则放进实体 / 值对象的原因：不用 Spring 就能测 |
| "集成测试连不上环境" | 规则用单元测试覆盖；只有 SQL / 事务传播才需要集成测试，跑不了就在汇报里点名 |
| "删了重写太浪费" | 沉没成本。真正的选择是：带测试重写（可信）vs 留着补测试（不可信） |
| "先留着当参考" | 你会照着它改测试，那就是事后测试 |
| "得先探索一下" | 可以。探索完扔掉，从 TDD 重新开始 |
| "测试太难写 = 设计有问题" | 听测试的：难测 = 难用 |
| "TDD 太慢" | TDD 才是务实路线：提交前抓 bug、敢重构。"务实"的捷径是把调试推到生产环境 |
| "存量代码没测试" | 你在改进它，给它补测试 |

## 红旗：出现这些就停下来重来

- 先写了实现再写测试
- 测试是事后补的
- 测试一跑就过（没见过它失败）
- 说不清测试为什么失败
- "待会儿再补测试"
- "就这一次"
- "我手动测过了"
- "先留着当参考" / "改一改用"
- "已经花了 X 小时，删了可惜"
- "TDD 太教条，我这情况特殊"

以上任何一条：删掉代码，从测试重来。

## 修 bug

发现 bug？先写一个能复现它的失败测试，再走循环。测试既证明修复，也防回归。没有复现测试就不修 bug。

```java
// Bug：本人重复提交核销，被当成"优惠券已被使用"拒绝
// RED
@Test
void redeemByShouldBeIdempotentWhenAlreadyRedeemedBySameUser() {
    Coupon coupon = unusedCoupon();
    coupon.redeemBy(7, new Date(1_500L));

    assertFalse(coupon.redeemBy(7, new Date(1_600L)), "本人重复提交应视为成功");
}
// 确认 RED → Failures: 1（抛出了 BusinessException）
// GREEN → redeemBy 里区分"本人已核销"与"他人已核销"
// REFACTOR → 如需要，把"是否已核销"抽成私有方法
```

## 完成前核对

- [ ] 每个新增的业务方法 / 分支都有测试
- [ ] 每个测试都先看到失败（打桩后的断言失败），再实现
- [ ] 失败原因符合预期（功能未实现，不是笔误）
- [ ] 每次只写了让测试通过的最少代码
- [ ] 新测试全绿；模块里原有的纯单元测试仍然全绿
- [ ] 跑过模块全量测试；失败的（包括不是你造成的）逐个写进汇报
- [ ] 测的是真实对象，mock 只在边界
- [ ] 异常分支和边界（0、null、空）都有用例

勾不全？就是跳过了 TDD，重来。

## 卡住了

| 问题 | 办法 |
|---|---|
| 不知道怎么测 | 先写出希望拥有的 API，再写断言 |
| 测试太复杂 | 设计太复杂，简化接口：规则搬进实体，应用服务只留编排 |
| 什么都得 mock | 耦合太重，用端口隔离外部系统 |
| 测试准备代码太长 | 抽测试辅助方法；还长就简化设计 |
| 领域代码里的 i18n 工具抛异常 | 它依赖 Spring 上下文。被测路径里改用界面语言的字面量文案 |
| 取不到当前用户 | 测试里把用户放进项目的上下文工具，`@AfterEach` 里清掉 |
| 想改生产代码"方便测试" | 只允许两种：把 `now` 作为参数传入、把依赖抽成字段。其余都是在给测试开后门 |

## 最终规则

```
生产代码存在 ⇔ 有一个先失败过的测试
否则就不是 TDD
```

没有用户同意，没有例外。
