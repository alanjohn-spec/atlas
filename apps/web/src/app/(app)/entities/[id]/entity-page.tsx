// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import Link from "next/link";
import { Overview, Sources } from "@/components/explore/entity-panel";
import { ResourceView } from "@/components/resource-view";
import { DemoBadge } from "@/components/ui/badge";
import { buttonStyles } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { api, type Schemas } from "@/lib/api";
import { useResource } from "@/lib/use-resource";

/** One template for every entity type (Part 2). Sections render only when they have content;
 * Activity (series) and Impact (causal links) join in Slices 5 and 7. */
export function EntityPage({ id }: { id: string }) {
  const detail = useResource(() => api.GET("/api/v1/entities/{entity_id}", { params: { path: { entity_id: id } } }));
  return (
    <ResourceView resource={detail} rows={6}>
      {(envelope) => <Content detail={envelope.data} meta={envelope.meta} />}
    </ResourceView>
  );
}

function Content({ detail, meta }: { detail: Schemas["EntityDetail"]; meta: Schemas["DataMeta"] }) {
  const context = detail.ancestors.map((a) => a.name).join(" › ");
  const onMap = detail.geometry_kind !== "none";
  return (
    <>
      <PageHeader
        question={detail.name}
        subtitle={
          <span className="inline-flex flex-wrap items-center gap-2">
            {detail.type_name}
            {context ? <span>· {context}</span> : null}
            {detail.is_demo ? <DemoBadge /> : null}
          </span>
        }
        controls={onMap ? <Link href={`/explore?entity=${detail.id}`} className={buttonStyles({ variant: "secondary" })}>Show on map</Link> : null}
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="space-y-6">
          <Panel title="Overview">
            <Overview detail={detail} />
          </Panel>
          {detail.commodity ? (
            <Panel title="Commodity">
              <dl className="grid grid-cols-[160px_1fr] gap-y-2 text-base">
                <dt className="text-muted">Class</dt>
                <dd>{detail.commodity.commodity_class.replace("_", " ")}</dd>
                <dt className="text-muted">Canonical unit</dt>
                <dd>{detail.commodity.canonical_unit}</dd>
                {detail.commodity.parent ? (
                  <>
                    <dt className="text-muted">Part of</dt>
                    <dd><Link className="text-accent underline underline-offset-2" href={`/entities/${detail.commodity.parent.id}`}>{detail.commodity.parent.name}</Link></dd>
                  </>
                ) : null}
                {detail.commodity.variants.length ? (
                  <>
                    <dt className="text-muted">Grades and products</dt>
                    <dd className="flex flex-wrap gap-x-3">
                      {detail.commodity.variants.map((v) => (
                        <Link key={v.id} className="text-accent underline underline-offset-2" href={`/entities/${v.id}`}>{v.name}</Link>
                      ))}
                    </dd>
                  </>
                ) : null}
              </dl>
            </Panel>
          ) : null}
        </div>
        <Panel title="Where this comes from">
          <Sources meta={meta} detail={detail} />
        </Panel>
      </div>
    </>
  );
}
