export const metadata={title:"找不到这个页面 · Playground"};
export default function NotFound(){
  return <main className="fallback">
    <a className="logo" href="/"><img width="42" height="38" alt="" src="/icon.svg"/>Playground</a>
    <small>404</small><h1>找不到这个页面</h1>
    <p className="muted">链接可能已失效，或地址输入有误。</p>
    <a className="primary" href="/">返回发现</a>
  </main>;
}
