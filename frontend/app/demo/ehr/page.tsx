import type { Metadata } from "next";
import EhrDemo from "@/components/ehr-demo";
export const metadata: Metadata = {
  title: "Demo Hospital EHR | Synthetic clinical record",
};
export default function Page() {
  return <EhrDemo />;
}
