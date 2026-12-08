import { CircleAlert, CircleCheck } from "lucide-react";
import { Icon } from "./Icon";

/** A short result inside a sheet: a check when it worked, an exclamation when it needs the person. */
export function Notice({ done, children }: { done?: boolean; children: string }) {
  return (
    <p className={done ? "sheet-notice done" : "sheet-notice warn"} role={done ? "status" : "alert"}>
      <Icon of={done ? CircleCheck : CircleAlert} size={20} />
      {children}
    </p>
  );
}
