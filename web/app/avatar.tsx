const palettes=[
  ["#37e3d3","#13334e"],["#a299ff","#2c2260"],["#ffbf76","#70382e"],
  ["#7bede1","#125358"],["#ff9ac2","#6c234c"],["#75bdff","#13366a"],["#bbeb82","#2d5434"],
];
export const portraits=["昵称首字","夜行猫","赤狐","水滴","小兔","宇航员","新芽"];
export function Avatar({index=0,name,size=35}:{index?:number;name:string;size?:number}){
  const [sky,ink]=palettes[index]??palettes[0];
  return <span className="avatar" aria-hidden="true">
    <svg width={size} height={size} viewBox="0 0 40 40">
      <rect width="40" height="40" fill={sky}/>
      {index===0?<text x="20" y="27" textAnchor="middle" fill={ink} fontSize="19" fontWeight="800">{[...name.trim()][0]?.toUpperCase()}</text>:<>
        {index===1&&<path d="M7 24L6 7L19 15H21L34 7L33 24" fill={ink}/>}
        {index===2&&<path d="M10 25L3 5L20 16L37 5L30 25" fill={ink}/>}
        {index===3&&<path d="M7 25L20 4L33 25" fill={ink}/>}
        {index===4&&<path d="M11 22Q2 0 13 3Q18 4 18 22M22 22Q22 4 27 3Q38 0 29 22" fill={ink}/>}
        {index===5&&<><circle cx="20" cy="22" r="17" fill="white"/><path d="M0 19h40v9H0z" fill="white"/></>}
        {index===6&&<path d="M20 18Q2 13 8 5Q18 5 20 13Q25 1 33 5Q32 14 20 18" fill={ink}/>}
        <path d="M6 33V25Q6 13 20 13Q34 13 34 25V33L30 41H10Z" fill={ink}/>
        <ellipse cx="14" cy="25" rx="2" ry="3" fill="white"/><ellipse cx="26" cy="25" rx="2" ry="3" fill="white"/>
        <path d="M18 30q2 2 4 0" stroke={sky} strokeWidth="1.6" fill="none" strokeLinecap="round"/>
      </>}
    </svg>
  </span>;
}
