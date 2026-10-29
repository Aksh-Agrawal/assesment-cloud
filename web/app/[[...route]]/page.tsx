import InstitutePortal from "@/components/institute-portal";
import Portal from "@/components/portal";
import StudentPortal from "@/components/student-portal";
export default async function Page({
  params,
}: {
  params: Promise<{ route?: string[] }>;
}) {
  const { route = [] } = await params;
  const staffRoutes = ["dashboard", "devices", "content", "assignments", "results", "updates", "settings"];
  if (route[0] === "teaching") return <InstitutePortal />;
  if (route[0] === "staff") return <Portal route={route.slice(1).length ? route.slice(1) : ["login"]} />;
  if (staffRoutes.includes(route[0])) return <Portal route={route} />;
  return <StudentPortal key={route.join("/")} route={route} />;
}
