export const steps:Record<string,string> = {
  context:"上下文预算",overflow:"重新分配预算",tool:"工具调用",tool_fallback:"兼容模式",constraints:"保护原版规则",palette:"画面对比",
  restore:"恢复草稿",cancelled:"任务已取消",visual:"视觉评审",resume:"恢复进度",review:"确定验收规则",edit:"修改游戏代码",
  backoff:"自动重试",reuse:"复用游戏包",queued:"等待开始",asset:"读取图片",planner:"策划玩法",implement:"编写游戏",package:"组装游戏包",
  verify:"浏览器试玩",repair:"修复游戏",accept:"确认结果",fail:"检查结果",upload:"保存版本",done:"生成完成"
};
export const creatorSteps:Record<string,string>={
  context:"整理创作内容",overflow:"调整处理范围",tool:"查阅资料",tool_fallback:"继续制作",constraints:"核对原版",palette:"对比画面",
  queued:"排队中",asset:"读取图片",planner:"规划玩法",review:"确定规则",implement:"制作游戏",
  edit:"修改游戏",package:"准备试玩",verify:"试玩检查",visual:"检查文字显示",repair:"自动修复",
  backoff:"稍后重试",resume:"继续生成",reuse:"恢复进度",accept:"试玩通过",fail:"试玩未通过",
  upload:"保存草稿",done:"生成完成",cancelled:"已取消",restore:"恢复版本",progress:"创作进度"
};
export type Scene="live"|"start"|"win";
export type Artwork={frame:Scene;x:number;y:number;zoom:number};
export function cropStyle(art?:Artwork){
  const pos=(art?.x??50)+"% "+(art?.y??50)+"%";
  return {objectPosition:pos,transformOrigin:pos,transform:"scale("+(art?.zoom??100)/100+")"};
}
export const frameNames:Record<Scene,string>={live:"试玩",start:"开场",win:"通关"};
export function frameURL(base:string,frame:Scene){
  return new URL(frame==="live"?"cover.png":"cover-"+frame+".png",base).href;
}
export type ReleaseInfo = {id:string;status:"pending"|"approved"|"rejected"|"cancelled"|"outdated";
  created_at:string;decided_at:string|null;reason:string;legacy:boolean;auto_revision:number|null;
  snapshot:{artwork?:Artwork;portfolio?:boolean;title:string;author:string;description:string;tag:string;controls:string;visibility:"public"|"link"}};
export const duration=(seconds:number)=>seconds>=60?Math.floor(seconds/60)+" 分 "+seconds%60+" 秒":seconds+" 秒";
export const topics={access:"登录与邀请",credits:"创作次数",publishing:"创作与发布",privacy:"隐私与数据",closure:"注销申请",other:"其他建议"};
export type Topic=keyof typeof topics;
export type Ticket={id:string;category:Topic;message:string;created_at:string;answered_at:string|null;reply:string|null};
export type PlaySignal="open"|"loaded"|"ready"|"start"|"complete"|"replay"|"next"|"failed";
export const reactions = {fun:"好玩",unclear:"没看懂",hard:"太难",stuck:"卡住了"} as const;
export const releaseLabels:Record<string,string>={
  pending:"等待审核",approved:"已通过",rejected:"退回修改",cancelled:"已撤回",outdated:"需重新送审"
};

export function releaseLabel(r:Pick<ReleaseInfo,"status"|"auto_revision">){
  return r.auto_revision!=null?"自动通过":releaseLabels[r.status];
}
