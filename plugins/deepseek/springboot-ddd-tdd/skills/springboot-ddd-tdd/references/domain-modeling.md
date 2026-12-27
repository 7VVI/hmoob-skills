# 领域建模：DDD 战术模式的务实落法

设计新规则、决定一段逻辑放哪一层、给贫血的 Service 瘦身之前读。

不引入新的分层框架，也不为"纯领域模型"再建一套与持久化实体互转的对象。做法是把 DDD 的战术概念**映射到现有包**上，再用依赖方向把领域层隔离出来，让它能脱离 Spring 测试。

## 统一语言

代码里的名字直接取自业务说法，一个词只用一个英文对应。

| 业务说法 | 代码里的词 | 不要写成 |
|---|---|---|
| 核销 / 作废 / 领取 | `redeem` / `revoke` / `receive` | `updateStatus`、`modify` |
| 支付 / 取消 / 关闭 | `pay` / `cancel` / `close` | `changeState` |
| 未使用 / 已使用 / 已作废 | `CouponStatusEnum.UNUSED` / `USED` / `VOID` | 魔法数字 `0` / `1` / `2` |
| 类型、渠道、来源 | 对应的枚举 | `Integer type`、`Integer channel` |

类名、方法名、Javadoc、日志、异常文案用同一套词。业务方能从方法名读出业务含义，才算统一。

## 聚合

聚合是一致性边界：一次事务里必须一起变更的一组对象，有一个根。聚合之间只用 ID 引用（`orderId`、`userId`），不持有对方的对象。

| 聚合根 | 聚合内 | 不变量（始终要成立的规则） |
|---|---|---|
| `Coupon` | — | 只有未使用且在有效期内的券才能核销；一张券只能被核销一次 |
| `Order` | `OrderItem` | 明细随订单一起写入；支付后才能发货；未支付才能取消 |

跨聚合的规则放在应用服务：把需要的数据查出来，再调用领域行为。一个聚合不去改另一个聚合的字段。

## 实体（聚合根）= `model/Xxx`

持久化实体就是聚合根。字段、注解、Lombok 保持现状，业务方法放在字段之后。

### 什么写成实体方法

- 状态变更：`redeemBy`、`cancel`、`markPaid`、`markSent`
- 只依赖自身状态的校验——直接写进变更方法做前置校验
- 对外确实需要的派生判断：`isExpired(Date now)`

### 什么不写

- 要 `Service` / `Mapper` 查数据的（跨聚合规则）→ 应用服务
- HTTP、JSON、线程、事务 → 各自所属的层
- Spring 注解、`LambdaQueryWrapper`

### 写法

```java
// model/Order.java
/**
 * 记录一次支付成功：状态改为已支付，写入支付时间和渠道
 *
 * @param paidAt  支付时间，由调用方传入
 * @param channel 支付渠道
 */
public void markPaid(Date paidAt, String channel) {
    if (!OrderStatusEnum.UNPAID.getCode().equals(status)) {
        throw new BusinessException(ErrorCode.BUSINESS_ERROR, "只有未支付的订单才能支付");
    }
    this.status = OrderStatusEnum.PAID.getCode();
    this.paidAt = paidAt;
    this.payChannel = channel;
}
```

1. 前置校验在前，用卫语句抛 `BusinessException`；状态变更放最后一步，校验没过不改任何字段。
2. `now` 作为参数传入。生产代码里 `new Date()` 会让测试无法确定时间。
3. 文案用界面语言的字面量。需要 Spring 上下文的 i18n 工具，纯单元测试里会抛异常。
4. 枚举比较写 `枚举.getCode().equals(字段)`，字段为 null 不会 NPE。
5. 业务代码不得绕过行为方法直接 `set` 实体的业务字段（`setStatus`、`setUsedBy`…）。`createTime`、`createBy` 这类审计字段可以由 service 写。
6. 对外暴露的无参布尔方法（`isXxx()`）会被 Jackson / fastjson 当成属性——实体转 JSON 进 MQ 或缓存时会多出一个字段。只在实体内部用的声明成 `private`；确实要公开的加 `@JsonIgnore`。
7. 方法体不超过 30 行、嵌套不超过 2 层。

## 值对象 = `domain/bo/<领域>/`

没有标识、描述一个值或一次计算结果的对象。

该建值对象的信号：同一组字段总是一起出现（起止时间、最小最大值）；一个计算要返回多个值；一个方法有 5 个以上同类型参数。

```java
// domain/bo/coupon/ValidityPeriod.java
/**
 * 有效期：含开始时刻，不含结束时刻
 */
@Value
@Builder
@AllArgsConstructor
public class ValidityPeriod {
    /**
     * 开始时刻
     */
    private final Date start;
    /**
     * 结束时刻
     */
    private final Date end;

    /**
     * 指定时刻是否在有效期内
     *
     * @param now 待判断的时刻
     */
    public boolean contains(Date now) {
        return !now.before(start) && now.before(end);
    }
}
```

- 默认不可变（`@Value` + `@Builder`）：没有 setter，"修改"就返回新实例。
- 需要 JSON 反序列化的（落库为 JSON、当 MQ 消息）改成 `@Data @Builder @NoArgsConstructor @AllArgsConstructor`。
- 纯计算放在它所描述的对象上：有效期判断放 `ValidityPeriod`，金额拆开放 `Money`，税率放价税对象。带业务含义的计算不要堆在外部厂商的 DTO 上，也不要放 `util/`。

## 枚举 = `domain/enums/`

```java
/**
 * 优惠券状态
 */
@Getter
@AllArgsConstructor
public enum CouponStatusEnum {
    //未使用
    UNUSED(0, "未使用"),
    //已使用
    USED(1, "已使用"),
    //已作废
    VOID(2, "已作废"),
    ;
    private final Integer code;
    private final String desc;

    /**
     * 按 code 查找
     *
     * @param code 编码
     */
    @JsonCreator
    public static CouponStatusEnum fromCode(Integer code) {
        if (code == null) {
            return null;
        }
        return Arrays.stream(CouponStatusEnum.values())
                .filter(e -> Objects.equals(e.getCode(), code))
                .findFirst()
                .orElse(null);
    }
}
```

- `@Getter @AllArgsConstructor`，常量 `(code, desc)`，每个常量上方一句注释。
- 新枚举的查找方法叫 `fromCode`，找不到返回 `null`，由调用方判空——不要用默认值吞掉非法输入。
- 作为请求体字段时加 `@JsonCreator`；作为 URL 参数时写转换器（见 `layer-patterns.md`）。
- 枚举可以带行为：常量上挂一个策略实例，是现成的"枚举 + 策略"。

## 领域服务、表服务、应用服务

项目里带 "Service" 的应该分三类，别混：

| 类型 | 位置 | 职责 | 允许依赖 |
|---|---|---|---|
| 领域服务 | `service/<领域>/XxxCalculator`、`XxxRule` | 纯计算、策略；不碰库、不碰容器（最多 `@Component` 便于注入） | 实体、值对象、枚举 |
| 表服务（仓储门面） | `service/XxxService extends IService<Model>` + `impl/XxxServiceImpl` | 单表存取、查询 | Mapper、实体 |
| 应用服务 | `service/<领域>/XxxBizService` + `impl/XxxBizServiceImpl` | 一个用例的编排；事务、锁、限流的边界 | 领域对象、表服务、端口、`TransactionTemplate` |

应用服务的方法体读起来应该像步骤目录，一行一步。下面是示意，步骤按实际用例来定：

```java
@Override
public Boolean redeem(CouponRedeemVo vo) {
    // 1. 加载并校验
    Coupon coupon = loadCoupon(vo.getCouponId());
    Order order = loadOrder(vo.getOrderId());
    // 2. 跨聚合规则
    checkThreshold(order, coupon);
    // 3. 领域行为
    boolean redeemed = coupon.redeemBy(vo.getUserId(), new Date());
    // 4. 落库
    saveRedeem(coupon, order);
    return true;
}
```

- 应用服务里出现比较业务字段的 `if`（`if (record.getStatus().equals(...))`）时，问自己"这条规则能不能搬到实体上"。只有需要查库或需要另一个聚合数据的判断才留下。
- 表服务只有数据职责。表服务方法里出现跨表编排或外部调用时，新建或下沉到 `*BizService`。

## 端口与适配器（防腐层）

外部系统（支付、短信、开票、对象存储、MQ、延迟队列）一律经端口访问，不让外部的 DTO 泄漏进领域层。

| 端口 | 适配器 | 外部系统 |
|---|---|---|
| `InvoiceGateway` | `TaxPlatformInvoiceGateway` | 税务平台开票 |
| `SmsSender` | `AliyunSmsSender` | 短信 |
| `OrderDelayMessageProducer` | `RedissonOrderDelayMessageProducer` | 订单延迟关闭 |

新增对接：接口放 `service/XxxGateway` / `XxxSender` / `IXxxProducer`，实现放 `impl/` 或基础设施包，外部响应 DTO 放 `domain/dto/<厂商>/`。端口方法用业务动作命名（`openInvoice`，不是厂商的接口名），进领域前转成 `domain/bo` 或实体字段；不让第三方 SDK 的异常类型穿过端口。

## 领域事件 = 本地事务消息

不建事件总线。"领域事件"用本地事务消息实现（Outbox）：

1. 业务事务内往本地消息表写一条待发送记录（状态 `WAIT_SEND`）。
2. 定时任务扫描待发送记录，投递到 MQ；失败按重试次数和下次重试时间再来。

业务数据和消息在同一事务落库，不会出现"库写了、消息丢了"。新事件照此，不要在事务里直接发 MQ。

## 决策流程

```
这段逻辑需要 HTTP / JSON / 线程吗？
  是 → 不属于领域层，放对应基础设施
  否 ↓
只依赖一个实体自己的状态吗？
  是 → 实体方法（model/），TDD
  否 ↓
是纯计算吗（不查库）？
  是 → 值对象（domain/bo/）或领域服务，TDD
  否 ↓
是单表的存取 / 查询吗？
  是 → 表服务 XxxServiceImpl（+ Mapper XML）
  否 ↓
跨聚合、要事务 / 锁 / 外部调用
  → 应用服务 XxxBizServiceImpl
    先把其中的单聚合规则下沉到实体方法，应用服务只留"加载 → 领域行为 → 落库 → 发消息"
```

### 依赖检查

领域层越界的 import 一眼能查出来，结果应为空（路径换成项目的）：

```bash
grep -rnE "^import (org\.springframework|com\.baomidou\.mybatisplus\.(core|extension)|(javax|jakarta)\.servlet|com\.alibaba\.fastjson|cn\.hutool\.http)" \
  <源码目录>/model <源码目录>/domain/bo <源码目录>/domain/enums
```

另外两条查不了、只能靠评审：不引用表服务（`*Service`）和 Mapper；不调 i18n 工具、当前用户上下文（都要运行期上下文）。

## 实例：给"优惠券核销"加规则

现状：核销的规则写成 service 事务回调里的内联 `if`，全部依赖实体 getter，只有起了 Spring 环境才能验证。

### 第 1 步：把规则列成表

| # | 规则 | 结果 | 归属 |
|---|---|---|---|
| 1 | 券不存在 | `DATA_NOT_EXIST` | 应用服务（要查库） |
| 2 | 订单金额未达到门槛 | `BUSINESS_ERROR` | 应用服务（要订单数据） |
| 3 | 不在有效期内 | `BUSINESS_ERROR` | 实体 + 值对象 |
| 4a | 已被本人核销 | 返回 `true`（幂等） | 实体 |
| 4b | 已被他人核销 | `BUSINESS_ERROR` | 实体 |
| 5 | 已作废 | `BUSINESS_ERROR` | 实体 |

规则 3、4、5 只看券自身，进 `redeemBy`；1、2 需要别的数据，留在应用服务。

### 第 2 步：特征测试钉住现有行为

搬规则是重构，行为必须不变。先把规则 3、4、5 写成用例，对照现有实现逐条确认期望——尤其是**顺序**："本人已核销则返回成功"必须排在"只有未使用的券才能核销"之前，否则本人重复提交会被误判成已作废。

### 第 3 步：RED → GREEN 写出实体方法

先写失败测试（见 `tdd.md`"领域对象：`new` 出来直接测"），打桩，确认失败，再实现：

```java
// model/Coupon.java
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
```

### 第 4 步：应用服务只留编排

```java
// service/coupon/impl/CouponBizServiceImpl.java
@Override
public Boolean redeem(CouponRedeemVo vo) {
    // 1. 加载聚合
    Coupon coupon = couponService.getById(vo.getCouponId());
    if (ObjectUtil.isNull(coupon)) {
        throw new BusinessException(ErrorCode.DATA_NOT_EXIST, "优惠券不存在");
    }
    // 2. 跨聚合规则：同时看订单和券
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

### 第 5 步：回归

跑 `CouponTests`、`CouponBizServiceImplTests` 和相关测试。有环境时跑集成测试验证整条链路。

## 存量代码怎么办

- 不做批量重构。改到哪个方法，就把那个方法里**你要动的规则**按本文搬进聚合根，动手前先补特征测试。
- 不改方法签名、不改接口路径、不改异常文案与错误码——搬规则是重构，行为必须不变。
- 表服务里的大段编排保持原位；只有新增的跨聚合用例才新建 `*BizService`。
- 评审只看新代码是否符合本文，老代码不追溯。

## 反模式

- 应用服务 / 表服务里比较业务字段的 `if` 越来越多 → 规则该进实体
- 实体只有 getter / setter，方法全在 Service → 贫血模型
- 实体里出现 Spring 注解、`getBean` → 领域层被容器污染，无法单测
- 实体 / 值对象里调 i18n 工具、读当前用户上下文 → 同上。当前用户由应用服务取出后作为参数传入
- 一个聚合直接 `set` 另一个聚合的字段 → 跨聚合变更放进应用服务的事务里
- 外部系统的 DTO 一路传到实体 → 防腐层失守
- 在事务回调里发 MQ / 调 HTTP，失败即回滚 → 用本地事务消息
