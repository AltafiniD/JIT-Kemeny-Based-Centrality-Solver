# -----------------------------------------------------------------------------
# <JIT KBC Solver: Julia Engine | Kemeny-based Centrality Solver>
# Copyright (C) 2026 Diego Altafini
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published
# by the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
# -----------------------------------------------------------------------------

module KemenySolver

include(joinpath(@__DIR__, "engine", "GeomUtils.jl"))
include(joinpath(@__DIR__, "engine", "GraphBuilder.jl"))
include(joinpath(@__DIR__, "engine", "Kementrality.jl"))

using .GeomUtils
using .GraphBuilder
using .Kementrality

export haversine_distance, euclidean_distance, compute_segment_length
export build_primal_graph, build_primal_from_uv
export compute_kbc

end # module
