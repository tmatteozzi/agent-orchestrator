import { DotBackground } from "@/components/ui/dot-background";
import { FlowCanvas } from "./flow-canvas";

export default function DashboardPage() {
  return (
    <>
      <h1 className="sr-only">Inicio</h1>
      <div className="absolute inset-0 isolate">
        <DotBackground />
        <FlowCanvas />
      </div>
    </>
  );
}
