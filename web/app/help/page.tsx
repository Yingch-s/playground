import {Playground} from "../playground";
import {currentUser} from "../session";
import {Help} from "./help";
import "./help.css";

export const metadata={title:"帮助与隐私 · Playground"};
export default async function HelpPage(){
  return <Playground games={[]} initialUser={await currentUser()} area="help"><Help/></Playground>;
}
