import {createInterface} from "node:readline";
import {ask} from "./water-pi.mjs";

for await (const line of createInterface({input:process.stdin,crlfDelay:Infinity})){
  const {system,user}=JSON.parse(line);
  try {
    const result=await ask(system,user,24000);
    console.log(JSON.stringify(result));
  } catch (error) {
    console.log(JSON.stringify({stop:"error",hostError:error.name,calls:null,sent:null,usage:null}));
  }
}
