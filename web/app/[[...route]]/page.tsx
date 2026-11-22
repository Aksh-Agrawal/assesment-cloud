import InstitutePortal from "@/components/institute-portal";
import Portal from "@/components/portal";
import StudentPortal from "@/components/student-portal";
import StudentPasswordRecovery from "@/components/student-password-recovery";
export default async function Page({
  params,
}: {
  params: Promise<{ route?: string[] }>;
}) {
  const { route = [] } = await params;
  if (route[0] === "forgot-password" || route[0] === "reset-password") {
    return <StudentPasswordRecovery key={route[0]} reset={route[0] === "reset-password"} />;
  }
  const staffRoutes = ["dashboard", "devices", "content", "assignments", "results", "updates", "settings"];
  if (route[0] === "teaching") return <InstitutePortal />;
  if (route[0] === "staff") return <Portal route={route.slice(1).length ? route.slice(1) : ["login"]} />;
  if (staffRoutes.includes(route[0])) return <Portal route={route} />;
  return <StudentPortal key={route.join("/")} route={route} />;
}
