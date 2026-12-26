import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { useI18n } from "../../i18n";
import { toast } from "../../lib/toast";
import { errorMessage } from "../../lib/error-codes";
import { Button } from "../../components/ui/button";
import { Card } from "../../components/ui/card";
import { Input, Label } from "../../components/ui/form";

/** Shared glossary libraries are independent of one project and can be linked by many. */
export function SharedLibraries({ pid }: { pid: string }) {
  const { t: tr } = useI18n();
  const qc = useQueryClient();
  const libraries = useQuery({
    queryKey: ["glossary-libraries"],
    queryFn: () => api.listSharedGlossaryLibraries(),
  });
  const links = useQuery({
    queryKey: ["project-glossary-libraries", pid],
    queryFn: () => api.listProjectGlossaryLibraries(pid),
    enabled: !!pid,
  });
  const [newLibrary, setNewLibrary] = useState({
    name: "",
    source_lang: "en",
    target_lang: "zh",
    description: "",
  });
  const [selected, setSelected] = useState<string>();
  const terms = useQuery({
    queryKey: ["glossary-library-terms", selected],
    queryFn: () => api.listSharedGlossaryTerms(selected!),
    enabled: !!selected,
  });
  const [term, setTerm] = useState({ source: "", target: "", note: "" });
  const [importFormat, setImportFormat] = useState<"json" | "csv">("json");
  const [importContent, setImportContent] = useState("");

  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: ["glossary-libraries"] });
    void qc.invalidateQueries({ queryKey: ["project-glossary-libraries", pid] });
    if (selected) void qc.invalidateQueries({ queryKey: ["glossary-library-terms", selected] });
  };
  const fail = (error: unknown) => toast.error(errorMessage(error, tr));
  const createLibrary = useMutation({
    mutationFn: () => api.createSharedGlossaryLibrary(newLibrary),
    onSuccess: (library) => {
      setNewLibrary({ name: "", source_lang: "en", target_lang: "zh", description: "" });
      setSelected(library.library_id);
      invalidate();
      toast.success("Shared glossary library created");
    },
    onError: fail,
  });
  const deleteLibrary = useMutation({
    mutationFn: (libraryId: string) => api.deleteSharedGlossaryLibrary(libraryId),
    onSuccess: invalidate,
    onError: fail,
  });
  const link = useMutation({
    mutationFn: (libraryId: string) => api.linkProjectGlossaryLibrary(pid, libraryId),
    onSuccess: invalidate,
    onError: fail,
  });
  const unlink = useMutation({
    mutationFn: (libraryId: string) => api.unlinkProjectGlossaryLibrary(pid, libraryId),
    onSuccess: invalidate,
    onError: fail,
  });
  const addTerm = useMutation({
    mutationFn: () => api.addSharedGlossaryTerm(selected!, term),
    onSuccess: () => {
      setTerm({ source: "", target: "", note: "" });
      invalidate();
    },
    onError: fail,
  });
  const deleteTerm = useMutation({
    mutationFn: (source: string) => api.deleteSharedGlossaryTerm(selected!, source),
    onSuccess: invalidate,
    onError: fail,
  });
  const importTerms = useMutation({
    mutationFn: () =>
      api.importSharedGlossary(selected!, {
        format: importFormat,
        content: importContent,
        on_conflict: "skip",
      }),
    onSuccess: (result) => {
      setImportContent("");
      invalidate();
      toast.success(`Imported ${result.imported}, updated ${result.updated}, skipped ${result.skipped}`);
    },
    onError: fail,
  });
  const linkedIds = new Set((links.data || []).map((link) => link.library_id));
  const selectedLibrary = libraries.data?.find((library) => library.library_id === selected);

  return (
    <Card className="space-y-4 p-4" data-testid="shared-glossary-libraries">
      <div>
        <h2 className="text-sm font-medium">Shared glossary libraries</h2>
        <p className="text-xs text-muted-foreground">
          Reuse one library across projects. Editing a shared library affects new tasks;
          running and resumed tasks keep their pinned snapshot.
        </p>
      </div>
      <div className="grid gap-2 sm:grid-cols-[1.5fr_0.6fr_0.6fr_1.5fr_auto]">
        <Input
          aria-label="Library name"
          placeholder="Library name"
          value={newLibrary.name}
          onChange={(event) => setNewLibrary({ ...newLibrary, name: event.target.value })}
        />
        <Input
          aria-label="Source language"
          placeholder="Source lang"
          value={newLibrary.source_lang}
          onChange={(event) => setNewLibrary({ ...newLibrary, source_lang: event.target.value })}
        />
        <Input
          aria-label="Target language"
          placeholder="Target lang"
          value={newLibrary.target_lang}
          onChange={(event) => setNewLibrary({ ...newLibrary, target_lang: event.target.value })}
        />
        <Input
          aria-label="Library description"
          placeholder="Description (optional)"
          value={newLibrary.description}
          onChange={(event) => setNewLibrary({ ...newLibrary, description: event.target.value })}
        />
        <Button
          disabled={!newLibrary.name.trim() || createLibrary.isPending}
          onClick={() => createLibrary.mutate()}
        >
          Create library
        </Button>
      </div>
      <div className="space-y-2">
        {(libraries.data || []).map((library) => {
          const linked = linkedIds.has(library.library_id);
          return (
            <div
              key={library.library_id}
              className="flex flex-wrap items-center gap-2 rounded-md border border-subtle p-3 text-sm"
            >
              <button
                type="button"
                className="min-w-0 flex-1 text-left"
                aria-expanded={selected === library.library_id}
                onClick={() =>
                  setSelected(selected === library.library_id ? undefined : library.library_id)
                }
              >
                <span className="font-medium">{library.name}</span>
                <span className="ml-2 text-xs text-muted-foreground">
                  {library.source_lang} → {library.target_lang} · rev {library.revision}
                  {linked ? " · linked to this project" : ""}
                </span>
              </button>
              {linked ? (
                <Button
                  variant="outline"
                  onClick={() => unlink.mutate(library.library_id)}
                  disabled={unlink.isPending}
                >
                  Unlink
                </Button>
              ) : (
                <Button
                  variant="outline"
                  onClick={() => link.mutate(library.library_id)}
                  disabled={link.isPending}
                >
                  Link to project
                </Button>
              )}
              <Button
                variant="outline"
                onClick={async () => {
                  const saved = await api.downloadSharedGlossary(library.library_id, "json");
                  if (saved) toast.success(`Saved ${saved.path}`);
                }}
              >
                JSON
              </Button>
              <Button
                variant="outline"
                onClick={async () => {
                  const saved = await api.downloadSharedGlossary(library.library_id, "csv");
                  if (saved) toast.success(`Saved ${saved.path}`);
                }}
              >
                CSV
              </Button>
              <Button
                variant="outline"
                disabled={deleteLibrary.isPending}
                onClick={() => deleteLibrary.mutate(library.library_id)}
              >
                Delete
              </Button>
            </div>
          );
        })}
        {libraries.data && libraries.data.length === 0 && (
          <p className="text-sm text-muted-foreground">No shared glossary libraries yet.</p>
        )}
      </div>
      {selected && (
        <div className="space-y-3 rounded-md border border-subtle p-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-medium">
              Terms · {selectedLibrary?.name || selected}
            </h3>
            <Button variant="outline" onClick={() => setSelected(undefined)}>
              Close
            </Button>
          </div>
          <div className="grid gap-2 sm:grid-cols-[1fr_1fr_1.5fr_auto]">
            <Input
              aria-label="Shared term source"
              placeholder="Source"
              value={term.source}
              onChange={(event) => setTerm({ ...term, source: event.target.value })}
            />
            <Input
              aria-label="Shared term target"
              placeholder="Target"
              value={term.target}
              onChange={(event) => setTerm({ ...term, target: event.target.value })}
            />
            <Input
              aria-label="Shared term note"
              placeholder="Note"
              value={term.note}
              onChange={(event) => setTerm({ ...term, note: event.target.value })}
            />
            <Button
              disabled={!term.source.trim() || !term.target.trim() || addTerm.isPending}
              onClick={() => addTerm.mutate()}
            >
              Add term
            </Button>
          </div>
          <ul aria-label="Shared glossary terms" className="divide-y divide-subtle">
            {(terms.data || []).map((item) => (
              <li key={item.source} className="flex items-center gap-2 py-2 text-sm">
                <span className="min-w-0 flex-1">
                  {item.source} → {item.target}
                  {item.note ? <span className="ml-2 text-xs text-muted-foreground">{item.note}</span> : null}
                </span>
                <Button
                  variant="outline"
                  onClick={() => deleteTerm.mutate(item.source)}
                  disabled={deleteTerm.isPending}
                >
                  Delete
                </Button>
              </li>
            ))}
          </ul>
          <div className="flex flex-wrap items-center gap-2">
            <Label htmlFor="shared-import-file">Import JSON/CSV</Label>
            <input
              id="shared-import-file"
              type="file"
              accept=".json,.csv,application/json,text/csv"
              onChange={async (event) => {
                const file = event.target.files?.[0];
                if (!file) return;
                setImportFormat(file.name.toLowerCase().endsWith(".csv") ? "csv" : "json");
                setImportContent(await file.text());
              }}
            />
            <Button
              variant="outline"
              disabled={!importContent || importTerms.isPending}
              onClick={() => importTerms.mutate()}
            >
              Import terms
            </Button>
          </div>
        </div>
      )}
    </Card>
  );
}
