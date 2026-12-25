> 交互设计 / React

# Radix UI：谁决定弹窗何时关闭？

把「修改昵称」做成弹窗，最值得看的时刻是服务器拒绝了这个昵称。用户还要继续改，输入框却可能已经消失。Radix 的价值在于把焦点、键盘与开关行为拆出来，让应用决定保存成功后再关。

## 一次失败，比一次成功更能说明问题

![弹窗保存的成功与失败分支](radix-dialog-flow.svg)

示意 · 回到输入框时，用户只需把「小周」改成「小周同学」。这条回路是业务代码要保证的体验。

## 拆开三个经常被混淆的状态

| 状态 | 谁负责 | 失败时应看到什么 |
|---|---|---|
| 弹窗是否打开 | 受控 Root | 仍然打开 |
| 输入的昵称 | 表单草稿 | 小周 |
| 保存请求 | 应用 | 解除等待，提示重名 |

如果把提交按钮直接包在 Dialog.Close 里，点击动作就会请求关闭；网络还没返回，界面已经失去了展示错误的位置。把取消交给 Close，把保存交给表单，在成功分支改变 open，才能区分这两种意图。

```jsx
// 逻辑示意，省略外层表单和请求实现
async function onSubmit(event) {
  event.preventDefault();
  setError("");
  try {
    await saveOrThrow(draft);
    setOpen(false);
  } catch {
    setError("保存失败，请检查后重试");
  }
}
```

这里约定保存失败必须抛错。若接口用正常返回值表示业务失败，就要先检查返回状态，否则仍会误关。示例还没有处理请求途中取消、重复提交和旧请求晚到。尤其是重新打开后，上一轮的成功回调不能关闭这一轮的弹窗。

## 为什么移动了 DOM，仍能共享状态？

![Dialog 结构图](radix-dialog-structure.svg)

Portal 默认把浮层放到文档主体，能绕开某些父容器的裁切。React 中的上下文仍连着 Root。它不会自动替你解决全站层叠顺序，也不会替你写标题。默认模态下，应检查 Tab 是否留在弹窗、Esc 退出后焦点是否返回。若提交后触发按钮被移除，就要另选合理的返回位置。

## 选型和回查

现有 React 设计系统想沿用自己的外观，优先看 Radix；需要已有外观的组件，先看 HeroUI；要把现成 Tailwind 页面区块嵌进 HTML，可从 Preline 开始。这里比较的是交付方式，未实跑。

[Dialog：Anatomy、异步关闭与 Keyboard Interactions](https://www.radix-ui.com/primitives/docs/components/dialog) · [React Portal](https://react.dev/reference/react-dom/createPortal) · [首次归档版本](https://github.com/radix-ui/primitives/blob/3d6a55007ad01f5175469a4ad462c3736f9dc069/README.md)
