// An engine sentence that holds numbers (UI_SPEC §3.1, invariant 5). The engine sends the parts of the sentence: text,
// clock times, and quantities as Valued. Each quantity goes through Valued, so it shows its unit and provenance chip.
// Nothing is parsed out of the string. With no parts (a sentence without numbers) the plain message is shown.
import { Fragment } from "react";
import { Valued } from "@/components/ui/Valued";
import type { MessagePart } from "@/lib/types";

export function Sentence({ message, parts }: { message: string; parts?: MessagePart[] | null }) {
  if (!parts || parts.length === 0) return <>{message}</>;
  return (
    <>
      {parts.map((p, i) =>
        p.quantity ? (
          <Valued key={i} v={p.quantity} />
        ) : p.clock !== null ? (
          <span key={i} className="font-mono">{p.clock}</span>
        ) : (
          <Fragment key={i}>{p.text}</Fragment>
        ),
      )}
    </>
  );
}
