# 分层代码模式：Web / Service / 持久化 / 基础设施

按"主题 + 代码"排列。示例里的类名是中性的：统一响应（`RestResult` / `ResponseHelper`）、业务异常（`BusinessException` / `ErrorCode`）、分页包装（`PageResult`）、登录校验注解，一律换成项目里对应的那一个；项目没有的，才按这里的形态补。

## Web 层

### Controller

```java
@Tag(name = "优惠券")
@RestController
@RequestMapping("/coupon")
public class CouponController {

    @Resource
    private CouponBizService couponBizService;

    @Operation(summary = "分页查询", description = "按状态查询优惠券")
    @GetMapping(value = "/findPage")
    public ResponseEntity<RestResult<PageResult<CouponPageDto>>> findPage(
            @RequestParam(value = "status", required = false) Integer status,
            @RequestParam(value = "page", defaultValue = "1") int page,
            @RequestParam(value = "size", defaultValue = "20") int size) {
        return ResponseHelper.success(couponBizService.findPage(status, page, size));
    }

    @Operation(summary = "核销优惠券", description = "用户在订单中使用一张优惠券")
    @PostMapping(value = "/redeem")
    public ResponseEntity<RestResult<Boolean>> redeem(@Valid @RequestBody CouponRedeemVo vo) {
        return ResponseHelper.success(couponBizService.redeem(vo));
    }
}
```

- 类注解顺序：Swagger `@Tag` → `@RestController` → 登录校验注解（放类上，一次管全部接口；豁免的方法单独标）→ `@RequestMapping`。
- 方法注解顺序：横切注解（操作日志、分布式锁、限流）→ 参数 / 响应文档注解 → `@Operation` → `@XxxMapping`。
- 一类业务一个 Controller，只做三件事：绑定参数、声明注解、调用**一个** service 方法。不在 Controller 里 try/catch（全局异常处理负责），不写业务 `if`，不直接用 Mapper 或实体。
- 路径 = 资源前缀 + 小驼峰动词，跟随同 Controller 已有风格：`GET /xxx/findPage`、`POST /xxx/add`、`POST /xxx/update`、`DELETE /xxx/delete/{id}`、`GET /xxx/{id}`。

返回值一律经项目的统一响应包装：

| 场景 | 返回 |
|---|---|
| 单个对象 | `ResponseEntity<RestResult<XxxDto>>` |
| 列表 | `ResponseEntity<RestResult<List<XxxDto>>>` |
| 分页 | `ResponseEntity<RestResult<PageResult<XxxPageDto>>>` |
| 操作结果 | `ResponseEntity<RestResult<Boolean>>` |
| 文件流 | `void` + 写 `HttpServletResponse` |

按调用方叠加项目已有的横切注解：

| 需要 | 加什么 |
|---|---|
| 需要登录 | 登录校验注解放类上；豁免的方法单独标 |
| 外部系统调用 | 开放接口标记 + 签名校验注解 |
| 留操作日志 | 操作日志注解 |
| 并发冲突敏感 | 分布式锁注解，key 取业务唯一键；同一用例有多个入口时放到 service 实现方法上 |
| 限流 | 限流注解，key 用 `业务:动作` |

GET 参数：时间范围用字符串接收（格式由项目统一约定）；分页参数固定叫 `page`、`size`，`page` 从 1 开始。POST 请求体写 `@Valid @RequestBody XxxVo`。

### 入参对象（Vo）

```java
/**
 * 优惠券核销请求
 */
@Data
public class CouponRedeemVo {

    @NotNull(message = "优惠券ID不能为空")
    @Schema(description = "优惠券ID")
    private Integer couponId;

    @NotNull(message = "订单ID不能为空")
    @Schema(description = "订单ID")
    private Integer orderId;
}
```

- `@Data`；字段上先校验注解（带 `message`）再 `@Schema(description)`。
- 校验只做格式类（非空、长度、邮箱、手机号、正则）。"记录是否存在""状态是否允许"这类要查库或看状态的规则不放这里，走领域行为。
- 自定义格式校验写成约束注解 + `ConstraintValidator`。
- 入参对象可以传进应用服务；由应用服务把它翻译成实体字段 / 值对象。表服务和 Mapper 不接收它。

### 出参对象（Dto）与读模型（Dao）

```java
/**
 * 优惠券详情
 */
@Data
public class CouponDetailDto implements Serializable {

    private static final long serialVersionUID = 1L;

    /**
     * 优惠金额
     */
    @Schema(description = "优惠金额")
    private BigDecimal discountAmount;

    /**
     * 有效期结束时间
     */
    @Schema(description = "有效期结束时间")
    private Date validTo;
}
```

- 出参对象：`@Data` + `implements Serializable`，字段写注释和 `@Schema`。不把实体直接返回给前端。
- 读模型：多表联查的扁平结果，只读不写库。它就是给前端用的投影，Controller 直接返回它是允许的。

### 分页

```java
// Mapper：分页参数固定叫 page，类型 Page<实体>，放最后
Page<CouponPageDto> selectPage(@Param("status") Integer status, @Param("page") Page<Coupon> page);

// 表服务：查完用项目的分页包装转一层
Page<CouponPageDto> result = couponMapper.selectPage(status, new Page<>(page, size));
return PageResult.of(result);
```

单表分页用 `LambdaQueryWrapper` + `page(new Page<>(page, size), wrapper)`；分页后要补关联字段时，先收集 ID 一次查完再分组，不要在循环里查库。

### 枚举入参

```java
// 请求体（JSON）：枚举里加 @JsonCreator 静态工厂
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
```

```java
// URL 参数 / 路径变量：写转换器并在 WebMvcConfigurer.addFormatters 注册
public class StringToCouponStatusEnumConverter implements Converter<String, CouponStatusEnum> {
    @Override
    public CouponStatusEnum convert(String source) {
        try {
            return CouponStatusEnum.fromCode(Integer.parseInt(source));
        } catch (NumberFormatException e) {
            return null;
        }
    }
}
```

### Excel 导出

```java
// Controller：返回 void，把 HttpServletResponse 传进 service
@PostMapping(value = "/export")
public void export(HttpServletResponse response, @RequestBody CouponQueryVo vo) {
    couponBizService.export(vo, response);
}

// service：导出行用专门的 Dto（字段上 @ExcelProperty），文件名带业务含义和时间戳
List<CouponExportDto> rows = coupons.stream().map(CouponExportDto::new).collect(Collectors.toList());
EasyExcel.write(response.getOutputStream(), CouponExportDto.class).sheet("优惠券").doWrite(rows);
```

导出失败只记日志，不要在已经写了响应头之后再抛业务异常。

## Service 层

三类 Service 的分工见 `domain-modeling.md`。这里讲表服务的写法，和应用服务里横切的东西。

### 表服务（仓储门面）

```java
/**
 * 优惠券表的数据库操作 Service
 */
public interface CouponService extends IService<Coupon> {

    /**
     * 按券码查询
     *
     * @param code 券码
     * @return 优惠券，不存在时为 null
     */
    Coupon getByCode(String code);
}
```

```java
@Service
public class CouponServiceImpl extends ServiceImpl<CouponMapper, Coupon> implements CouponService {

    @Resource
    private CouponMapper couponMapper;

    @Override
    public Coupon getByCode(String code) {
        LambdaQueryWrapper<Coupon> queryWrapper = new LambdaQueryWrapper<>();
        queryWrapper.eq(Coupon::getCode, code).last("LIMIT 1");
        return getOne(queryWrapper);
    }
}
```

- 接口每个方法写 Javadoc（`@param` / `@return`）。
- 简单查询用 `LambdaQueryWrapper`；`getById` / `save` / `updateById` / `removeById` / `list` / `count` / `page` 直接用 `IService` 的，不再包一层同名方法。
- 限定条数用 `.last("LIMIT 1")`；只更新指定列用 `LambdaUpdateWrapper`；条件开关写 `wrapper.eq(ObjectUtil.isNotNull(status), Coupon::getStatus, status)`。

### Mapper 与 XML

```xml
<mapper namespace="com.example.coupon.mapper.CouponMapper">

    <select id="selectPage" resultType="com.example.coupon.domain.dto.CouponPageDto">
        select c.id,
               c.code,
               c.status,
               c.discount_amount as discountAmount
        from coupon c
        <where>
            <if test="status != null">
                and c.status = #{status}
            </if>
        </where>
        order by c.id desc
    </select>
</mapper>
```

- 新 SQL 才需要 XML；能用 wrapper 表达的不要写 XML。
- 多参数一律 `@Param`；动态条件用 `<where>` + `<if test="x != null and x != ''">`。
- 列别名写驼峰，直接映射到出参对象 / 读模型。
- 新增或修改的 SQL 必须配一个集成测试验证，单测覆盖不到它。

### 事务

三种场景三种写法：

| 场景 | 写法 |
|---|---|
| 一个用例里多次写库，要整体成败 | `TransactionTemplate`（注入 bean），`execute` / `executeWithoutResult` |
| 单个 service 方法要事务 | `@Transactional(rollbackFor = Exception.class)` |
| 外层可能回滚，但这条状态必须留下 | `@Transactional(propagation = Propagation.REQUIRES_NEW, rollbackFor = Exception.class)` |

```java
// 回调里捕获异常后：先标记回滚，再抛出或返回失败。少了 setRollbackOnly，半截数据会被提交
transactionTemplate.executeWithoutResult(status -> {
    try {
        couponService.updateById(coupon);
        orderService.applyDiscount(orderId, coupon.getDiscountAmount());
    } catch (Exception ex) {
        log.error("优惠券核销失败，couponId：{}", coupon.getId(), ex);
        status.setRollbackOnly();
        throw new BusinessException(ErrorCode.BUSINESS_ERROR, "优惠券核销失败");
    }
});
```

- 外部调用（HTTP、MQ、文件上传）放在数据库事务之外。必须先落库再调外部时：独立事务落库 → 调外部 → 失败则回写状态 → 由定时任务重试。
- 自调用不走代理：同一个类里 `this.method()` 调用带事务 / 锁 / 限流注解的方法，注解不生效。经代理调用，或把方法挪到另一个 bean。

### 并发与幂等

```java
// 回调等不是方法入口的场景：编程式锁，必须配 finally unlock
RLock lock = redissonClient.getLock("coupon:redeem:" + orderId);
boolean locked = lock.tryLock(2, TimeUnit.SECONDS);
if (!locked) {
    throw new BusinessException(ErrorCode.BUSINESS_ERROR, "操作过于频繁，请稍后重试");
}
try {
    ...
} finally {
    lock.unlock();
}
```

- 锁的 key 取业务唯一键（订单号、流水号、券码）。
- 拿不到锁的处理要明确（返回失败 / 抛异常），不要静默继续往下执行。
- 项目有分布式锁注解时，放在 service 实现方法上，效果相同。

### 当前用户与租户

- 当前用户从项目的上下文工具取（由登录校验切面写进线程上下文）。领域方法不直接读它：应用服务取出来作为参数传入。
- 定时任务、回调里没有请求上下文。需要用户的调用前显式放一个系统用户，`finally` 里清掉。
- 多租户项目：查询被自动加租户条件时，任务扫描全量数据要用项目提供的忽略开关包一层；新表要纳入过滤时记得登记。
- `createBy` / `updateBy` 用当前登录名填充。

### 业务异常与错误码

```java
// 业务规则不满足
throw new BusinessException(ErrorCode.BUSINESS_ERROR, "优惠券已被使用");
// 数据不存在
throw new BusinessException(ErrorCode.DATA_NOT_EXIST, "优惠券不存在");
```

- 只抛项目统一的业务异常。裸 `RuntimeException` 会被当成未知错误，返回 500。
- 错误码选语义最贴切的（数据不存在、参数非法、重复数据、业务错误……）。不轻易新增错误码，除非前端要按码区分。
- 文案用界面语言的字面量。需要中英双语时，要么让全局异常处理器按错误码翻译，要么保证被测路径不依赖请求上下文。
- 不吞异常：`catch (Exception e) {}`、只打日志不处理都不行。捕获后要么回写状态并继续，要么标记回滚后抛出。
- 对方不是浏览器的回调接口自己捕获异常，返回对方约定的结构。

项目没有统一业务异常时，按这个最小形态补一个，再配 `@RestControllerAdvice` + `@ExceptionHandler` 转成统一响应（业务异常返回错误码和文案，其它异常返回通用错误且不外泄堆栈）：

```java
@Getter
public class BusinessException extends RuntimeException {
    private final ErrorCode errorCode;

    public BusinessException(ErrorCode errorCode, String message) {
        super(message);
        this.errorCode = errorCode;
    }
}
```

### 日志

```java
// 类上标 @Slf4j，变量名固定是 log。方法体里：
log.info("核销优惠券，couponId: {}, orderId: {}", couponId, orderId);
log.warn("获取锁失败，跳过本次处理，订单号：{}", orderNo);
log.error("开票接口返回失败:{}", JSON.toJSONString(response));
log.error("优惠券核销失败，couponId：{}", couponId, e);
```

- 用 `{}` 占位，不要字符串拼接。日志带上定位问题用的业务键。
- 异常对象作为最后一个参数传给 `log.error`，框架自己打堆栈。
- 不用 `System.out`、`printStackTrace()`。
- 级别：关键动作 `info`；可容忍的异常 `warn`；需要人看的失败 `error`。

## 基础设施

### 定时任务

```java
@Slf4j
@Component
public class CouponExpireJob {

    @Resource
    private CouponService couponService;

    @Scheduled(cron = "0 */10 * * * ?")
    public void expireCoupons() {
        // 1. 扫描：任务没有请求上下文，跳过租户过滤
        List<Coupon> expired = couponService.listExpired(new Date());
        if (CollectionUtil.isEmpty(expired)) {
            return;
        }
        // 2. 逐条处理：一条失败记日志后继续，不中断整批
        for (Coupon coupon : expired) {
            try {
                coupon.expire();
                couponService.updateById(coupon);
            } catch (Exception ex) {
                log.error("优惠券作废失败，couponId：{}", coupon.getId(), ex);
            }
        }
    }
}
```

用 XXL-Job、PowerJob 等调度平台时实现它的处理器接口，方法体相同。要点：

- 扫描数据时跳过租户过滤；需要当前用户的调用前显式放一个系统用户，`finally` 里清掉。
- 一条记录失败不能中断整批。
- 任务可能重复调度，写操作前先判断状态，保证幂等。
- 返回给调度平台的摘要用中文写清处理了多少条。

### 消息

```java
// 端口：业务代码只依赖接口
public interface OrderDelayMessageProducer {

    /**
     * 发送订单超时关闭的延迟消息
     *
     * @param orderNo      订单号
     * @param delayMinutes 延迟时间，单位：分钟
     */
    void sendOrderCancelMessage(String orderNo, long delayMinutes);
}
```

```java
// 适配器：Redisson 延迟队列、MQ 延迟消息、定时任务轮询，随项目而异
@Service
public class RedissonOrderDelayMessageProducer implements OrderDelayMessageProducer {

    @Resource
    private RedissonClient redissonClient;

    @Override
    public void sendOrderCancelMessage(String orderNo, long delayMinutes) {
        RBlockingQueue<String> queue = redissonClient.getBlockingQueue("order-delay-queue");
        redissonClient.getDelayedQueue(queue).offer(orderNo, delayMinutes, TimeUnit.MINUTES);
    }
}
```

- 端口放 `IXxxProducer` / `XxxSender`，实现放基础设施包，业务代码只依赖接口。
- 消费线程用项目统一的线程池，不自建线程。
- 业务数据和消息必须一致时用本地事务消息（见 `domain-modeling.md`），不在事务里直接发 MQ。

### 第三方对接

```java
// 端口：方法语义是业务动作，不是厂商接口名
public interface InvoiceGateway {
    InvoiceResult openInvoice(InvoiceRequest request);
}

// 适配器：把厂商响应翻译成模块类型或业务异常
@Slf4j
@Service
public class TaxPlatformInvoiceGateway implements InvoiceGateway {

    @Resource
    private OkHttpClient okHttpClient;

    @Override
    public InvoiceResult openInvoice(InvoiceRequest request) {
        // 1. 组装厂商报文  2. 调用  3. 解析  4. 失败转 BusinessException(ErrorCode.XXX_API_ERROR, "…")
        ...
    }
}
```

1. 端口：`service/XxxGateway` / `XxxSender` 接口。
2. 适配器：`impl/` 或基础设施包，`@Slf4j @Service`。
3. 外部响应 DTO 放 `domain/dto/<厂商>/`，在适配器内转成模块类型。
4. HTTP：注入 `OkHttpClient` bean，不要每次 `new`。
5. 密钥、地址走配置中心，不写死。
6. 外部不可用时，不把 SDK 的裸异常抛到应用服务。

### 配置

```java
/**
 * 优惠券配置
 */
@Data
@ConfigurationProperties(prefix = "coupon")
public class CouponProperties {
    /**
     * 单个用户最多持有的券数
     */
    private Integer maxHoldPerUser = 10;
}
```

新增配置项：`XxxProperties` + `@ConfigurationProperties(prefix = "模块.功能")`，在某个 `@Configuration` 类上用 `@EnableConfigurationProperties(XxxProperties.class)` 启用。配置文件不提交真实密钥。

### 自定义注解 + 切面

同一类横切逻辑（防重复提交、操作日志、数据权限）写成一个注解，不散落在业务方法里：

| 文件 | 职责 |
|---|---|
| `annotation/Xxx` | 注解定义：`@Target` + `@Retention(RUNTIME)` + `@Documented`，类头写用途 |
| 切面或拦截器 | `@Aspect`，或 `MethodInterceptor` + `AbstractBeanFactoryAwareAdvisingPostProcessor` |
| 上下文工具 | 业务方法往里放变量（`putVariable`），切面取出来用，用完清掉 |

- 注解靠代理生效：类内部 `this.method()` 自调用不会触发。
- 业务方法抛异常时切面的"后置处理"不会执行，"成功后记录"类的切面天然不记录失败。

### 异步

```java
@Async("logExecutor")
@Override
public void recordRedeemLog(CouponRedeemVo vo) {
    ...
}
```

- `@Async` 必须指定线程池 bean。手工提交任务时用同一个池，不自建线程。
- 请求上下文（`RequestContextHolder` 这类普通 ThreadLocal）不会传到异步线程：需要的数据在调用前取好，作为参数传入。
- 异步方法不参与调用方的事务；失败只记日志，不影响主流程。

## 方法体

- 不超过 30 行；嵌套不超过 2 层；参数不超过 5 个，超了封装成值对象。
- 卫语句提前返回，成功路径线性往下走。
- 步骤用 `// 1.` `// 2.` 标出来；超过三步就抽私有方法，方法名 = 动词 + 名词。
- 注释解释"为什么"，不复述"做什么"。
