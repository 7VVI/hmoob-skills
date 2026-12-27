# 独立 Skill

存放不绑定平台的 Skill，每个 Skill 一个目录，入口是 `SKILL.md`，不依赖 ZCode 或 DeepSeek Harness 的插件机制。

| Skill | 说明 |
|---|---|
| [springboot-ddd-tdd](springboot-ddd-tdd/) | Spring Boot 业务后端统一写法：DDD 领域模型分层、以项目既有为准的编码规范、先写失败测试的 TDD 流程，附三份参考（领域建模、测试策略、各层代码模式） |

## 与插件的关系

要打包进某个插件的 Skill，直接放在 `plugins/<平台>/<插件名>/skills/` 下，不在这里重复放。

`springboot-ddd-tdd` 目前同时存在于三处，内容必须保持一致，修改时三处一起改：

- `skills/springboot-ddd-tdd/`（本目录）
- [ZCode 插件](../plugins/zcode/springboot-ddd-tdd/)里的 `skills/springboot-ddd-tdd/`
- [DeepSeek Harness 插件](../plugins/deepseek/springboot-ddd-tdd/)里的 `skills/springboot-ddd-tdd/`

在仓库根目录校验三处是否一致（没有输出即一致）：

```bash
diff -r skills/springboot-ddd-tdd plugins/zcode/springboot-ddd-tdd/skills/springboot-ddd-tdd
diff -r skills/springboot-ddd-tdd plugins/deepseek/springboot-ddd-tdd/skills/springboot-ddd-tdd
```

目录约定见[仓库首页](../README.md)。
