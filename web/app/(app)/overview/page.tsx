import { OverviewScreen } from "@/components/overview/OverviewScreen";

export const metadata = { title: "Overview · UshmaShift" };

export default async function OverviewPage({ searchParams }: { searchParams: Promise<{ scenario?: string }> }) {
  const { scenario } = await searchParams;
  return <OverviewScreen scenarioId={scenario ?? "reference_day"} />;
}
