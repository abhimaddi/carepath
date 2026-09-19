import Staff from "@/components/staff";
export default async function Page({
  params,
}: {
  params: Promise<{ encounterId: string }>;
}) {
  return <Staff id={(await params).encounterId} />;
}
