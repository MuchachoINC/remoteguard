-- expect: RG001@7:high RG005@6:medium
-- A client table is relayed to every other client without any checks.
local Players = game:GetService("Players")
local remote = ReplicatedStorage.ParticleRemote

remote.OnServerEvent:Connect(function(player, particle)
	particle.Global = nil
	for _, other in Players:GetPlayers() do
		if other ~= player then
			remote:FireClient(other, particle)
		end
	end
end)
