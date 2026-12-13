import { useDocuments } from "../hooks/use-api";
import { Card } from "../components/ui/card";
import { EmptyState, ErrorState } from "../components/status";

const cropLabels: Record<string, string> = { cai_xanh: "Cải xanh", ngo: "Ngò", cai_cuc: "Cải cúc", rau_muong: "Rau muống", xa_lach: "Xà lách" };

export function DocumentsPage() {
  const documents = useDocuments();
  return <div className="space-y-5"><div><h1 className="text-2xl font-bold">Tài liệu tham khảo</h1><p className="mt-1 text-slate-600">Các tài liệu có nguồn rõ ràng mà hệ thống có thể dùng để hỗ trợ trả lời.</p></div>{documents.isPending && <Card>Đang tải danh mục tài liệu…</Card>}{documents.error && <ErrorState message={documents.error.message} />}{documents.data && <Card>{!documents.data.items.length ? <EmptyState title="Tài liệu đang được cập nhật" detail="Vui lòng quay lại sau để xem các tài liệu tham khảo." /> : <div className="overflow-auto"><table className="w-full text-left text-sm"><thead className="text-slate-500"><tr><th>Tiêu đề / nguồn</th><th>Cây trồng liên quan</th><th>Liên kết</th></tr></thead><tbody>{documents.data.items.map((item) => <tr className="border-t align-top" key={item.document_id}><td className="py-3"><p className="font-medium">{item.title}</p><p className="text-slate-500">{item.source_org ?? "Không rõ tổ chức"}{item.published_date ? ` · ${item.published_date}` : ""}</p></td><td>{item.crop_tags.map((crop) => cropLabels[crop] ?? "Cây trồng khác").join(", ") || "Tài liệu chung"}</td><td>{item.source_url ? <a className="text-emerald-700 underline" href={item.source_url} target="_blank" rel="noreferrer">Xem tài liệu</a> : "—"}</td></tr>)}</tbody></table></div>}</Card>}</div>;
}
