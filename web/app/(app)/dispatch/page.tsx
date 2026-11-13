import { DispatcherScreen } from "@/components/dispatch/DispatcherScreen";

export const metadata = { title: "Dispatcher · UshmaShift" };

export default async function DispatchPage({ searchParams }: { searchParams: Promise<{ scenario?: string }> }) {
  const { scenario } = await searchParams;
  return <DispatcherScreen scenarioId={scenario ?? "reference_day"} />;
}
