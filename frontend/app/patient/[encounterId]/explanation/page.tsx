import Patient from "@/components/patient";
export default async function Page({
  params,
}: {
  params: Promise<{ encounterId: string }>;
}) {
  return <Patient id={(await params).encounterId} view="explanation" />;
}
