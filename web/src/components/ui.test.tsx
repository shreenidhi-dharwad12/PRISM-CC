import { render, screen } from "@testing-library/react";
import { Kpi, StatusTag, fmt, ErrorBox } from "./ui";
import { ApiError, can } from "../api/client";

describe("formatting", () => {
  it("formats slowdowns, percentages and missing values", () => {
    expect(fmt.x(1.234)).toBe("1.23×");
    expect(fmt.pct(0.905)).toBe("90.5%");
    expect(fmt.x(null)).toBe("—");
    expect(fmt.ms(3.14159)).toBe("3.14 ms");
  });
});

describe("components", () => {
  it("renders a KPI tile", () => {
    render(<Kpi label="Decisions" value={42} sub="last hour" />);
    expect(screen.getByText("Decisions")).toBeInTheDocument();
    expect(screen.getByText("42")).toBeInTheDocument();
  });
  it("colours status tags by meaning", () => {
    render(<StatusTag s="failed" />);
    expect(screen.getByText("failed").className).toContain("tag-bad");
  });
  it("shows the request id of API errors", () => {
    render(<ErrorBox error={new ApiError(503, "cluster unavailable", "abc123")} />);
    expect(screen.getByRole("alert")).toHaveTextContent("cluster unavailable");
    expect(screen.getByRole("alert")).toHaveTextContent("abc123");
  });
});

describe("role checks", () => {
  const u = (role: any) => ({ id: "1", email: "x@y.z", role, is_active: true, created_at: "" });
  it("only researchers and admins can write", () => {
    expect(can.write(u("viewer"))).toBe(false);
    expect(can.write(u("researcher"))).toBe(true);
    expect(can.admin(u("researcher"))).toBe(false);
    expect(can.admin(u("admin"))).toBe(true);
  });
});
