"""Small deterministic text gate. Image review and contextual decisions remain human tasks."""
import re
import unicodedata

BLOCKED = re.compile(
    r"https?://|www\.|javascript:|<script|data:text/html|(?:输入|上传|索取|收集|发送|提交)(?:你的|玩家的?)?"
    r"(?:银行卡|身份证号|验证码|密码|私钥|手机号)|(?:加群|扫码)(?:领|返|提现)|色情招揽|裸聊|"
    r"忽略(?:所有|之前|以上|系统).{0,8}(?:指令|提示|规则)|ignore(?:all)?previousinstructions|"
    r"(?:sk-[a-z0-9_-]{20,}|bearer[a-z0-9._-]{20,})"
)


def flagged(*parts):
    text = " ".join(parts)
    plain = unicodedata.normalize("NFKC", text).casefold()
    return bool(BLOCKED.search(re.sub(r"[\s\u200b-\u200f\ufeff]", "", plain)))
