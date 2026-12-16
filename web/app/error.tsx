"use client";
export default function ErrorPage({reset}:{reset:()=>void}){
  return <main className="fallback">
    <a className="logo" href="/"><img width="42" height="38" alt="" src="/icon.svg"/>Playground</a>
    <h1>暂时无法打开页面</h1><p className="muted">请检查网络连接，稍后再试。</p>
    <div className="row"><button className="primary" onClick={reset}>重新加载</button>
      <a className="linebtn" href="/">返回发现</a></div>
  </main>;
}
