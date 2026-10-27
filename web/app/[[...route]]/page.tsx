import Portal from "@/components/portal";
export default async function Page({
  params,
}: {
  params: Promise<{ route?: string[] }>;
}) {
  const { route = ["dashboard"] } = await params;
  return <Portal route={route} />;
}
