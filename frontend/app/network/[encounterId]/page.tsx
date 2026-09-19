import Network from "@/components/network";
export default async function Page({
  params,
}: {
  params: Promise<{ encounterId: string }>;
}) {
  return <Network id={(await params).encounterId} />;
}
